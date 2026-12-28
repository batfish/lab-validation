#!/usr/bin/env bash
#
# Terminate the lab-validation EC2 instance, delete its NAT gateway, and
# release the NAT gateway's Elastic IP. The private subnet, route table, and
# S3 endpoint are free and kept for the next launch. The NAT gateway is
# shared with instances launched from other hosts, and is kept while one of
# them is pending or running; that instance's teardown deletes it.
#
# Usage:
#   ./ec2-teardown.sh              # Uses instance from ~/.lab-validation/instance.json
#   ./ec2-teardown.sh i-0abc123    # Terminate specific instance

set -euo pipefail

STATE_DIR="${HOME}/.lab-validation"
STATE_FILE="${STATE_DIR}/instance.json"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=ec2-network.sh
source "${SCRIPT_DIR}/ec2-network.sh"

if [[ $# -ge 1 ]]; then
    INSTANCE_ID="$1"
else
    if [[ ! -f "${STATE_FILE}" ]]; then
        echo "Error: no instance state found at ${STATE_FILE}" >&2
        echo "Provide an instance ID as argument, or run ec2-launch.sh first." >&2
        exit 1
    fi
    INSTANCE_ID=$(python3 -c "import json; print(json.load(open('${STATE_FILE}'))['instance_id'])")
fi

echo "Terminating instance: ${INSTANCE_ID}"
aws ec2 terminate-instances --instance-ids "${INSTANCE_ID}" \
    --query 'TerminatingInstances[0].CurrentState.Name' --output text \
    || echo "Instance ${INSTANCE_ID} not found (it may have auto-terminated)."

OTHERS=$(lab_other_instances "${INSTANCE_ID}")
if [[ -n "${OTHERS}" ]]; then
    echo "Keeping the NAT gateway: in use by ${OTHERS//$'\t'/, }."
else
    lab_delete_nat_gateways
fi

# Remove state file
rm -f "${STATE_FILE}"
echo "Instance terminated. State file removed."
