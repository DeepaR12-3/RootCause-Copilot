# Readiness and liveness probes

## The difference
A liveness probe asks whether the container should be restarted. A readiness probe asks whether it should receive traffic. A failing readiness probe removes the pod from the service's endpoints but does not restart it, so the restart count stays flat while traffic stops reaching it.

## Readiness failures
The pod shows Running but not ready, and events report that the readiness probe failed with a status code. Common causes are a dependency warming up, a slow startup, a probe path or port that's wrong, or a check that is stricter than what the service really needs.

## How to investigate
Call the probe endpoint directly and read its response. Read the application's logs around the failures. Check initialDelaySeconds, periodSeconds and failureThreshold, since a slow service can fail a probe that fires too early.

## Resolution
Fix the failing dependency or the probe settings. Don't make a liveness probe depend on external services, because a database outage would then restart every pod and make the incident worse.
