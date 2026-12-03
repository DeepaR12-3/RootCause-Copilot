# Unexpected pod termination

## What it looks like
A pod stops once and returns, with its restart count rising by one and no crash loop. Events show a Killing message and the last state may show exit code 137 or 143. There is no error in the application log before the stop, because the process was stopped from outside and didn't fail by itself.

## How to investigate
Check who or what stopped it: a person or script deleting the pod, a rolling update, a node drain, or eviction under node pressure. Check events on the pod and the node, and compare the time with any deployment or maintenance work. A single restart with no application error points away from a code defect.

## Resolution
Often no fix is needed if the pod came back and the cause was planned. Run several replicas with a PodDisruptionBudget so that losing one pod does not interrupt the service, and handle SIGTERM for a clean shutdown.
