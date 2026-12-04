-- Current quality-agent sessions. Select the collection's time range in Logfire.
-- Inspect status, conversation_id, duration_ms and usage inside attributes.
SELECT start_timestamp, trace_id, span_name, attributes
FROM records
WHERE service_name = 'industrial-reporting-agent'
  AND span_name = 'reporting_session'
  AND kind = 'span'
  AND attributes->>'agent_contract' = 'quality-v1'
ORDER BY start_timestamp DESC
LIMIT 100
