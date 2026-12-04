"""Reporting contracts with real fixture tools and offline PydanticAI models."""
import json
from copy import deepcopy

import pytest
from pydantic_ai.exceptions import UsageLimitExceeded
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import FunctionModel
from pydantic_ai.usage import RequestUsage

from est_prog.capstone_reporting.quality_agent import run_quality_agent
from est_prog.capstone_reporting.monitoring import configure_monitoring, monitoring_session

FILTERS = {"period": {"date_from": "2026-03-01", "date_to": "2026-03-31"}}
pytestmark = pytest.mark.asyncio


def summary_model():
    def respond(messages, info):
        returns = [p for m in messages for p in m.parts if isinstance(p, ToolReturnPart)]
        if not returns:
            return ModelResponse(parts=[ToolCallPart('analyze_quality', FILTERS,
                                                     tool_call_id='summary')],
                                 usage=RequestUsage(input_tokens=100, output_tokens=20))
        assert returns[-1].content['totals']['removed_boards'] == 8
        return ModelResponse(parts=[TextPart('Dades sintètiques: 8 plaques retirades. capstone-quality-demo 2026-04-02')],
                             usage=RequestUsage(input_tokens=200, output_tokens=30))
    return FunctionModel(respond, model_name='gpt-4o-mini')


async def test_real_tools_result_history_and_cost_contract():
    result = await run_quality_agent('Resum març 2026',
                             model=summary_model(), today='2026-10-16')
    assert result['answer'] == 'Dades sintètiques: 8 plaques retirades. capstone-quality-demo 2026-04-02'
    assert result['reference_date'] == '2026-10-16'
    assert len(result['tool_calls']) == 1
    assert json.loads(result['tool_calls'][0]['arguments']) == FILTERS
    assert result['tool_calls'][0]['result']['totals']['removed_boards'] == 8
    assert result['usage']['requests'] == 2
    assert result['usage']['input_tokens'] == 300
    assert result['usage']['output_tokens'] == 50
    assert result['usage']['estimated_cost_usd'] == pytest.approx(.000075)
    assert result['session_usage'] == result['usage']
    json.dumps(result)  # Streamlit stores serializable dictionaries.


async def test_followup_replays_evidence_without_mutating_input_and_groups_costs():
    model = summary_model()
    with monitoring_session('gpt-4o-mini') as costs:
        first = await run_quality_agent('Resum', model=model)
        original = deepcopy(first['message_history'])
        second = await run_quality_agent('I el detall?', model=model,
                                 message_history=first['message_history'])
    assert first['message_history'] == original
    assert len(second['message_history']) > len(original)
    assert first['trace_id'] == second['trace_id']
    assert second['usage']['requests'] == 1
    assert costs.requests == 3
    assert costs.input_tokens == 500


async def test_failed_model_call_keeps_known_usage(monkeypatch):
    from logfire.testing import TestExporter
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    exporter = TestExporter()
    configure_monitoring(send_to_logfire=False,
                         additional_span_processors=[SimpleSpanProcessor(exporter)])
    calls = 0
    def respond(messages, info):
        nonlocal calls
        calls += 1
        if calls == 1:
            return ModelResponse(parts=[ToolCallPart('analyze_quality', FILTERS)],
                                 usage=RequestUsage(input_tokens=100, output_tokens=20))
        raise ConnectionError('offline')
    try:
        with pytest.raises(ConnectionError):
            await run_quality_agent('Summary', model=FunctionModel(respond))
        sessions = [s for s in exporter.exported_spans if s.name == 'reporting_session'
                    and s.attributes.get('logfire.span_type') == 'span']
        assert sessions[-1].attributes['input_tokens'] == 100
        assert sessions[-1].attributes['missing_usage'] == 1
    finally:
        configure_monitoring(send_to_logfire=False)


@pytest.mark.parametrize("streaming", [False, True])
async def test_request_limit_stops_before_extra_model_call(streaming):
    calls = 0
    def respond(messages, info):
        nonlocal calls
        calls += 1
        return ModelResponse(parts=[ToolCallPart('analyze_quality', FILTERS)])
    from pydantic_ai.models.function import DeltaToolCall

    async def stream(messages, info):
        part = respond(messages, info).parts[0]
        yield {0: DeltaToolCall(name=part.tool_name, json_args=part.args_as_json_str())}

    async def collect(event):
        pass

    model = FunctionModel(respond, stream_function=stream, model_name="gpt-4o-mini")
    with monitoring_session("gpt-4o-mini") as costs:
        with pytest.raises(UsageLimitExceeded):
            await run_quality_agent('Summary', model=model, max_rounds=1,
                            on_event=collect if streaming else None)
    assert calls == 1
    assert costs.requests == 1
    assert costs.missing_usage == 0


@pytest.mark.parametrize('query,kwargs', [('', {}), ('ok', {'max_rounds': 0}),
                                        ('ok', {'message_history': [{}]})])
async def test_invalid_input_fails_before_model_call(query, kwargs):
    def unexpected(messages, info):
        raise AssertionError('Model must not run')
    with pytest.raises(ValueError):
        await run_quality_agent(query, model=FunctionModel(unexpected), **kwargs)


async def test_streaming_executes_complete_arguments_and_resets_provisional_text():
    from pydantic_ai.models.function import DeltaToolCall
    events = []
    async def stream(messages, info):
        if not any(isinstance(p, ToolReturnPart) for m in messages for p in m.parts):
            yield 'Consulto les dades…'
            yield {0: DeltaToolCall(name='analyze_quality', json_args='{"period":{',
                                   tool_call_id='summary')}
            yield {0: DeltaToolCall(json_args='"date_from":"2026-03-01",')}
            yield {0: DeltaToolCall(json_args='"date_to":"2026-03-31"}}')}
        else:
            yield 'Dades sintètiques: '
            yield '8 plaques retirades. capstone-quality-demo 2026-04-02'
    async def collect(event):
        if event['type'] == 'tool_start':
            assert json.loads(event['arguments']) == FILTERS
        events.append(event)
    result = await run_quality_agent('Resum',
        model=FunctionModel(stream_function=stream), on_event=collect)
    assert result['answer'] == 'Dades sintètiques: 8 plaques retirades. capstone-quality-demo 2026-04-02'
    assert [e['round'] for e in events if e['type'] == 'round_start'] == [1, 2]
    assert [e['type'] for e in events].count('tool_start') == 1
    assert [e['type'] for e in events].count('tool_end') == 1
    assert events[-1] == {'type': 'completed', 'result': result}
    assert ''.join(e['delta'] for e in events if e['type'] == 'text_delta'
                   and e['round'] == 2) == result['answer']


async def test_ui_failed_turn_messages_are_accepted_after_native_history():
    first = await run_quality_agent('Summary', model=summary_model())
    history = first['message_history'] + [
        {'role': 'user', 'content': 'Follow-up'},
        {'role': 'assistant', 'content': 'No s’ha pogut completar la consulta.'},
    ]
    result = await run_quality_agent('Torna-hi', model=summary_model(),
                             message_history=history)
    assert result['answer'].startswith('Dades sintètiques')


async def test_callback_failure_and_cancellation_never_emit_completed():
    import asyncio
    async def stream(messages, info):
        yield 'Partial'
        yield ' answer'
    for failure in (RuntimeError('consumer failed'), asyncio.CancelledError()):
        events = []
        async def collect(event):
            events.append(event)
            if event['type'] == 'text_delta':
                raise failure
        with pytest.raises(type(failure)):
            await run_quality_agent('Summary',
                model=FunctionModel(stream_function=stream), on_event=collect)
        assert not any(e['type'] == 'completed' for e in events)


async def test_output_validator_recovers_missing_dataset_without_repeating_tools():
    calls = 0
    def respond(messages, info):
        nonlocal calls
        calls += 1
        if calls == 1:
            return ModelResponse(parts=[ToolCallPart('analyze_quality', FILTERS)])
        text = 'Dades sintètiques: 8' if calls == 2 else 'Dades sintètiques: 8 capstone-quality-demo 2026-04-02'
        return ModelResponse(parts=[TextPart(text)])
    result = await run_quality_agent('Summary', model=FunctionModel(respond))
    assert calls == 3
    assert len(result['tool_calls']) == 1
    assert 'capstone-quality-demo 2026-04-02' in result['answer']


@pytest.mark.parametrize('outcome', ['success', 'failure', 'cancellation'])
async def test_agent_context_releases_model_on_every_exit(outcome):
    import asyncio

    class ManagedModel(FunctionModel):
        entered = False
        closed = False

        async def __aenter__(self):
            self.entered = True
            return self

        async def __aexit__(self, *args):
            self.closed = True

    async def respond(messages, info):
        assert model.entered
        if outcome == 'failure':
            raise ConnectionError('offline')
        if outcome == 'cancellation':
            raise asyncio.CancelledError()
        return ModelResponse(parts=[TextPart('Quina secció?')])

    model = ManagedModel(respond)
    if outcome == 'success':
        await run_quality_agent('Resum', model=model)
    else:
        error = ConnectionError if outcome == 'failure' else asyncio.CancelledError
        with pytest.raises(error):
            await run_quality_agent('Resum', model=model)
    assert model.closed


async def test_native_instrumentation_exports_model_and_tool_spans():
    from logfire.testing import TestExporter
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    exporter = TestExporter()
    configure_monitoring(send_to_logfire=False,
                         additional_span_processors=[SimpleSpanProcessor(exporter)])
    try:
        result = await run_quality_agent('Summary', model=summary_model())
        spans = [s for s in exporter.exported_spans
                 if s.attributes.get('logfire.span_type') != 'pending_span']
        model_spans = [s for s in spans if s.attributes.get('gen_ai.operation.name') == 'chat']
        assert len(model_spans) == 2
        assert any(s.attributes.get('gen_ai.tool.name') == 'analyze_quality' for s in spans)
        assert len({s.context.trace_id for s in spans}) == 1
        assert f'{spans[0].context.trace_id:032x}' == result['trace_id']
    finally:
        configure_monitoring(send_to_logfire=False)
