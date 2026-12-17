#!/bin/bash
# node test of the portable job: the same container and bundle a runner uses. usage: job/test_node.sh <first> <last> [out]
cd "$(dirname "$0")/.."; O=${3:-jobtest}; mkdir -p $O; s=$(date +%s)
docker rm -f sv2job_test > /dev/null 2>&1
docker run --rm --name sv2job_test --cpus 4 -e THREADS=4 -e BUDGET_MIN=${BUDGET_MIN:-300} -v $PWD/job:/job:ro -v $PWD/job_bundle:/in:ro -v $PWD/$O:/out \
  ghcr.io/librelane/librelane:3.0.14 bash /job/run_frames.sh $1 $2 /in /out > $O/console.log 2>&1
echo "$(date +%T) TEST_END $1-$2 $(( $(date +%s) - s )) s" >> $O/console.log
