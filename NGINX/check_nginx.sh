#!/bin/bash
code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 2 http://127.0.0.1/)
[ "$code" != "000" ] && [ "$code" != "502" ] && [ "$code" != "504" ]
