# Network latency and packet loss between services

## Latency
If a caller reports slow upstream requests while the upstream service reports fast responses, the delay lies between them. Compare the client-side latency of the call with the server-side latency of the same request. A distributed trace shows this as a gap between the parent span and the child span.

## Packet loss
Packet loss shows up as intermittent timeouts and connection resets while both services stay healthy and ready. Some requests succeed, which separates it from a full outage. Timeouts that come and go with a healthy upstream suggest the network path and not the application.

## How to investigate
Check whether all upstreams are affected or only one. Look at recent changes to network policies, service mesh rules, or nodes. Check whether errors are timeouts or immediate refusals: refusals mean the target isn't listening, while timeouts mean the traffic or the reply was lost or delayed.

## Resolution
Fix the network path or policy. Use sensible timeouts and retries with backoff on the client, and make retried operations safe to repeat.
