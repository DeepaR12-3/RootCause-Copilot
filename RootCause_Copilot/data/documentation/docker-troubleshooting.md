# Docker container troubleshooting

## Container exits immediately
Read the container's logs and its exit code. A container stops when its main process ends, so a process that runs in the background or finishes quickly ends the container too. Check the entrypoint and command.

## Exit codes
Exit code 0 means normal completion. 1 means an application error. 125 means Docker itself failed. 126 and 127 mean the command couldn't run or wasn't found. 137 means killed by SIGKILL, often because of memory limits. 143 means stopped by SIGTERM.

## Images and disk
A full disk causes confusing failures when pulling images or writing logs. Use multi-stage builds and slim base images to keep images small. Cleaning up images and volumes deletes data, so check what they hold first.

## Networking
Inside a container, localhost means the container itself and not the host. Containers should reach each other by service name on a shared network.
