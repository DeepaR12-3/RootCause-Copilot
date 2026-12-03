# OOMKilled and memory exhaustion

## What it means
The kernel killed a container because it used more memory than its limit allows. The last termination state shows reason OOMKilled and exit code 137. The pod restarts, so the service may look healthy again while the problem remains.

## How to investigate
Compare the memory limit with the real memory use over time. Steady growth until the limit suggests a memory leak or unbounded cache. A sudden jump suggests one large request or a batch job. High restart counts with OOMKilled as the reason confirm a repeating pattern.

## Resolution
If usage is legitimate, raise the memory limit and request. If memory grows without bound, fix the leak; a higher limit only delays the next kill. Bound caches and queues. Restarting clears memory for a while but does not address the cause.
