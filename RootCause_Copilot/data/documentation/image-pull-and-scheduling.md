# Image pull and scheduling failures

## ImagePullBackOff
The node can't download the container image. Events on the pod give the reason. Check for a misspelled image name or tag, a missing image, a private registry without valid credentials, or no network access to the registry. The container never starts, so there are no application logs to read.

## Pending and FailedScheduling
A pod stays Pending when no node can accept it. The FailedScheduling event explains why, for example insufficient memory or CPU, or a node selector or taint that nothing matches. Compare the pod's resource requests with the node's free capacity.

## Rollout failures
A Deployment reports ProgressDeadlineExceeded when new pods don't become ready in time. The old pods keep serving during this. Look at the new pods for image, crash or readiness problems, then fix the cause or roll back.
