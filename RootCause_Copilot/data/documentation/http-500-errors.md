# HTTP 500 error spikes

## What it means
HTTP 500 means the application failed while handling a request. Compare with HTTP 502 and 503, which usually mean a proxy or the service could not reach a healthy backend. A rising 500 ratio with stack traces in the service's own logs points to a defect or bad input in that service.

## How to investigate
Find which service first returned the error by following a failed trace to its deepest failing span. Group the log messages by exception type. Check whether the errors began right after a deployment or configuration change, and whether they affect all requests or only some routes or inputs. Check the dependencies: if the database and upstreams are healthy, the service's own code is the likely source.

## Resolution
Roll back a recent change if the errors started with it. Fix the unhandled exception shown in the logs. Add validation for the input that triggers it. A restart can clear bad in-memory state but will not fix a code defect.
