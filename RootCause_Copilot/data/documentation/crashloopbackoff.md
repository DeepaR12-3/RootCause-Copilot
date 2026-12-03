# CrashLoopBackOff troubleshooting

## What it means
A container keeps exiting soon after it starts. Kubernetes restarts it, waiting longer before each attempt: 10 seconds, then 20, doubling up to 5 minutes. CrashLoopBackOff is a symptom and not a root cause. The real reason is whatever makes the process exit.

## How to investigate
Read the logs of the previous container, because the current one may not have started yet. Check the last termination state for its exit code and reason. Exit code 1 usually means the application raised an unhandled error. Exit code 137 means the process was killed, often for exceeding memory. Exit code 78 is a common convention for a configuration error.

## Common causes
An unhandled exception during startup. A missing or invalid configuration value. A dependency that the application requires at startup is unreachable. A wrong command or entrypoint in the container image.

## Resolution
Fix the underlying error shown in the logs. Restarting the pod will not help if the same error occurs on every start. Roll back to the last working version if a recent deployment introduced the problem.
