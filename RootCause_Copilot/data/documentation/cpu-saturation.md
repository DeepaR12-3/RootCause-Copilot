# High CPU and CPU saturation

## What it looks like
A service uses nearly all the CPU it can get, and its request latency rises. In Kubernetes, a container that reaches its CPU limit is throttled rather than killed, so there are no restarts and no error logs. Slowness without errors, together with high CPU, is the typical pattern.

## How to investigate
Check CPU over several minutes, because a brief spike is normal. Check whether the rise followed a traffic increase or a deployment. If traffic is flat and CPU is high, suspect a code problem such as a busy loop or an inefficient query. Look at the service's own latency: if it is slow itself, the service is the bottleneck and not the network.

## Resolution
Scale out if the work can be shared between replicas. Raise the CPU limit if it is set too low for normal load. Profile and fix the code if a recent change caused the increase.
