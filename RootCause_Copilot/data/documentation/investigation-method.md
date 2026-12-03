# General incident investigation method

## Separate facts from guesses
Write down what you have directly observed, such as a status, a log line or a metric. Keep inferences and hypotheses apart from those facts. A hypothesis should say what evidence would disprove it.

## Follow the dependency chain
Start at the visible symptom and walk down through what the service calls. The deepest failing component usually explains the failures above it. Errors that begin at the same time across several services often share one cause.

## Use the timeline
Compare when each symptom started. A cause comes before its effects. Check what changed just before the first symptom: deployments, configuration, traffic and infrastructure.

## Know when to stop
If the evidence doesn't support a conclusion, say the cause is not yet known and collect more data. A wrong confident answer costs more time than an honest unknown.
