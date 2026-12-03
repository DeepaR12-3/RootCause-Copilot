# Invalid application configuration

## Symptoms
The service exits during startup and logs a message that names a setting, such as invalid configuration or a value that can't be parsed. In Kubernetes the pod goes into CrashLoopBackOff and the error repeats exactly on each start. The problem often begins right after a ConfigMap, Secret or environment variable change.

## How to investigate
Read the first error in the previous container's logs. Compare the current configuration with the last working version. Check for wrong types, such as text where a number is expected, missing required variables, and wrong URLs.

## Resolution
Correct the value and redeploy. Restarting won't help, since the same value is read again. Validate configuration at startup, fail with a clear message, and review configuration changes like code.
