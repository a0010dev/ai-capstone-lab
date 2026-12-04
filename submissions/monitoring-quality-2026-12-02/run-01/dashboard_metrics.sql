-- Current-agent operational summary. Costs are known estimates, not billing.
-- unknown_cost_turns must be shown alongside estimated_cost_usd_known_sum.
SELECT
  attributes->>'status' AS status,
  COUNT(*) AS turns,
  SUM(CAST(attributes->>'input_tokens' AS BIGINT)) AS input_tokens,
  SUM(CAST(attributes->>'output_tokens' AS BIGINT)) AS output_tokens,
  SUM(CAST(attributes->>'requests' AS BIGINT)) AS model_requests,
  AVG(CAST(attributes->>'duration_ms' AS DOUBLE PRECISION)) / 1000 AS mean_seconds,
  SUM(CAST(attributes->>'estimated_cost_usd' AS DOUBLE PRECISION)) AS estimated_cost_usd_known_sum,
  COUNT(*) - COUNT(CAST(attributes->>'estimated_cost_usd' AS DOUBLE PRECISION)) AS unknown_cost_turns
FROM records
WHERE service_name = 'industrial-reporting-agent'
  AND span_name = 'reporting_session'
  AND kind = 'span'
  AND attributes->>'agent_contract' = 'quality-v1'
GROUP BY attributes->>'status'
