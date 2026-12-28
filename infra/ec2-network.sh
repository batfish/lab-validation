# shellcheck shell=bash
#
# Egress networking for the lab-validation instance. Sourced by
# ec2-launch.sh and ec2-teardown.sh.
#
# VPC Block Public Access in block-ingress mode drops internet traffic
# through an internet gateway, including replies to connections an instance
# opens, but allows traffic through a NAT gateway. The instance therefore
# runs in a private subnet of the default VPC and reaches the internet (apt,
# GitHub, SSM) through a NAT gateway, and S3 through a gateway endpoint.
#
# The private subnet, its route table, and the S3 endpoint are free and are
# kept between launches. The NAT gateway and its Elastic IP are billed by
# the hour, so each launch creates them and ec2-teardown.sh deletes them.
# Instances launched from different hosts share them, so a teardown keeps
# them while another lab-validation instance is pending or running. An
# instance that auto-terminates deletes its own NAT gateway first (see
# ec2-setup.sh); the next launch or teardown releases the Elastic IP left
# behind.
#
# Every resource carries the tag Project=lab-validation.

LAB_TAG_KEY="Project"
LAB_TAG_VALUE="lab-validation"
LAB_PRIVATE_NAME="lab-validation-private"

_lab_tags() {
    local resource_type="$1" name="$2"
    echo "ResourceType=${resource_type},Tags=[{Key=${LAB_TAG_KEY},Value=${LAB_TAG_VALUE}},{Key=Name,Value=${name}}]"
}

# Pick an availability zone that offers the instance type and has a default
# subnet. Sets globals: LAB_VPC_ID, LAB_AZ, LAB_PUBLIC_SUBNET_ID.
lab_pick_az() {
    local instance_type="$1"
    LAB_VPC_ID=$(aws ec2 describe-vpcs --filters Name=is-default,Values=true \
        --query 'Vpcs[0].VpcId' --output text)
    if [[ -z "${LAB_VPC_ID}" || "${LAB_VPC_ID}" == "None" ]]; then
        echo "Error: no default VPC in ${AWS_DEFAULT_REGION}." >&2
        return 1
    fi
    local azs az subnet
    azs=$(aws ec2 describe-instance-type-offerings --location-type availability-zone \
        --filters "Name=instance-type,Values=${instance_type}" \
        --query 'InstanceTypeOfferings[].Location' --output text | tr '\t' '\n' | sort)
    for az in ${azs}; do
        subnet=$(aws ec2 describe-subnets \
            --filters "Name=vpc-id,Values=${LAB_VPC_ID}" "Name=availability-zone,Values=${az}" \
                "Name=default-for-az,Values=true" \
            --query 'Subnets[0].SubnetId' --output text)
        if [[ -n "${subnet}" && "${subnet}" != "None" ]]; then
            LAB_AZ="${az}"
            LAB_PUBLIC_SUBNET_ID="${subnet}"
            return 0
        fi
    done
    echo "Error: no default subnet in an AZ that offers ${instance_type}." >&2
    return 1
}

# Find or create the private route table, private subnet in LAB_AZ, and S3
# gateway endpoint. Sets globals: LAB_ROUTE_TABLE_ID, LAB_PRIVATE_SUBNET_ID.
lab_ensure_private_subnet() {
    LAB_ROUTE_TABLE_ID=$(aws ec2 describe-route-tables \
        --filters "Name=vpc-id,Values=${LAB_VPC_ID}" "Name=tag:Name,Values=${LAB_PRIVATE_NAME}" \
        --query 'RouteTables[0].RouteTableId' --output text)
    if [[ -z "${LAB_ROUTE_TABLE_ID}" || "${LAB_ROUTE_TABLE_ID}" == "None" ]]; then
        echo "Creating route table: ${LAB_PRIVATE_NAME}"
        LAB_ROUTE_TABLE_ID=$(aws ec2 create-route-table --vpc-id "${LAB_VPC_ID}" \
            --tag-specifications "$(_lab_tags route-table "${LAB_PRIVATE_NAME}")" \
            --query 'RouteTable.RouteTableId' --output text)
    fi

    LAB_PRIVATE_SUBNET_ID=$(aws ec2 describe-subnets \
        --filters "Name=vpc-id,Values=${LAB_VPC_ID}" "Name=availability-zone,Values=${LAB_AZ}" \
            "Name=tag:Name,Values=${LAB_PRIVATE_NAME}" \
        --query 'Subnets[0].SubnetId' --output text)
    if [[ -z "${LAB_PRIVATE_SUBNET_ID}" || "${LAB_PRIVATE_SUBNET_ID}" == "None" ]]; then
        # The default VPC is 172.31.0.0/16 with default subnets in the low
        # /20s; take the first free /20 from 172.31.128.0 up.
        local vpc_cidr base third cidr
        vpc_cidr=$(aws ec2 describe-vpcs --vpc-ids "${LAB_VPC_ID}" \
            --query 'Vpcs[0].CidrBlock' --output text)
        base="${vpc_cidr%.*.*}"
        LAB_PRIVATE_SUBNET_ID=""
        for third in 128 144 160 176 192 208 224 240; do
            cidr="${base}.${third}.0/20"
            if LAB_PRIVATE_SUBNET_ID=$(aws ec2 create-subnet --vpc-id "${LAB_VPC_ID}" \
                    --availability-zone "${LAB_AZ}" --cidr-block "${cidr}" \
                    --tag-specifications "$(_lab_tags subnet "${LAB_PRIVATE_NAME}")" \
                    --query 'Subnet.SubnetId' --output text 2>/dev/null); then
                echo "Created private subnet ${LAB_PRIVATE_SUBNET_ID} (${cidr}) in ${LAB_AZ}"
                break
            fi
            LAB_PRIVATE_SUBNET_ID=""
        done
        if [[ -z "${LAB_PRIVATE_SUBNET_ID}" ]]; then
            echo "Error: no free /20 for a private subnet in ${vpc_cidr}." >&2
            return 1
        fi
    fi
    local assoc
    assoc=$(aws ec2 describe-route-tables --route-table-ids "${LAB_ROUTE_TABLE_ID}" \
        --query "RouteTables[0].Associations[?SubnetId=='${LAB_PRIVATE_SUBNET_ID}'].RouteTableAssociationId" \
        --output text)
    if [[ -z "${assoc}" ]]; then
        aws ec2 associate-route-table --route-table-id "${LAB_ROUTE_TABLE_ID}" \
            --subnet-id "${LAB_PRIVATE_SUBNET_ID}" >/dev/null
    fi

    local s3_service="com.amazonaws.${AWS_DEFAULT_REGION}.s3" endpoint
    endpoint=$(aws ec2 describe-vpc-endpoints \
        --filters "Name=vpc-id,Values=${LAB_VPC_ID}" "Name=service-name,Values=${s3_service}" \
            "Name=vpc-endpoint-type,Values=Gateway" \
        --query 'VpcEndpoints[0].VpcEndpointId' --output text)
    if [[ -z "${endpoint}" || "${endpoint}" == "None" ]]; then
        echo "Creating S3 gateway endpoint"
        aws ec2 create-vpc-endpoint --vpc-id "${LAB_VPC_ID}" --service-name "${s3_service}" \
            --route-table-ids "${LAB_ROUTE_TABLE_ID}" \
            --tag-specifications "$(_lab_tags vpc-endpoint lab-validation-s3)" >/dev/null
    elif ! aws ec2 describe-vpc-endpoints --vpc-endpoint-ids "${endpoint}" \
            --query 'VpcEndpoints[0].RouteTableIds' --output text \
            | tr '\t' '\n' | grep -qx "${LAB_ROUTE_TABLE_ID}"; then
        aws ec2 modify-vpc-endpoint --vpc-endpoint-id "${endpoint}" \
            --add-route-table-ids "${LAB_ROUTE_TABLE_ID}" >/dev/null
    fi
}

# Reuse the lab-validation NAT gateway in LAB_PUBLIC_SUBNET_ID if an earlier
# launch left one, else create one, and point the private route table's
# default route at it. Sets global: LAB_NAT_GATEWAY_ID.
lab_ensure_nat_gateway() {
    LAB_NAT_GATEWAY_ID=$(aws ec2 describe-nat-gateways \
        --filter "Name=tag:${LAB_TAG_KEY},Values=${LAB_TAG_VALUE}" "Name=state,Values=available" \
            "Name=subnet-id,Values=${LAB_PUBLIC_SUBNET_ID}" \
        --query 'NatGateways[0].NatGatewayId' --output text)
    if [[ -n "${LAB_NAT_GATEWAY_ID}" && "${LAB_NAT_GATEWAY_ID}" != "None" ]]; then
        echo "Reusing NAT gateway: ${LAB_NAT_GATEWAY_ID}"
    else
        echo "Creating NAT gateway in ${LAB_PUBLIC_SUBNET_ID}..."
        local allocation_id
        allocation_id=$(aws ec2 allocate-address --domain vpc \
            --tag-specifications "$(_lab_tags elastic-ip lab-validation-nat)" \
            --query 'AllocationId' --output text)
        LAB_NAT_GATEWAY_ID=$(aws ec2 create-nat-gateway --subnet-id "${LAB_PUBLIC_SUBNET_ID}" \
            --allocation-id "${allocation_id}" \
            --tag-specifications "$(_lab_tags natgateway lab-validation-nat)" \
            --query 'NatGateway.NatGatewayId' --output text)
        aws ec2 wait nat-gateway-available --nat-gateway-ids "${LAB_NAT_GATEWAY_ID}"
        echo "NAT gateway: ${LAB_NAT_GATEWAY_ID}"
    fi
    if ! aws ec2 replace-route --route-table-id "${LAB_ROUTE_TABLE_ID}" \
            --destination-cidr-block 0.0.0.0/0 --nat-gateway-id "${LAB_NAT_GATEWAY_ID}" 2>/dev/null; then
        aws ec2 create-route --route-table-id "${LAB_ROUTE_TABLE_ID}" \
            --destination-cidr-block 0.0.0.0/0 --nat-gateway-id "${LAB_NAT_GATEWAY_ID}" >/dev/null
    fi
}

# Print the IDs of the lab-validation instances that are pending or running,
# other than the one given.
lab_other_instances() {
    local except="${1:-}"
    aws ec2 describe-instances \
        --filters "Name=tag:${LAB_TAG_KEY},Values=${LAB_TAG_VALUE}" \
            "Name=instance-state-name,Values=pending,running" \
        --query "Reservations[].Instances[] | [?InstanceId!='${except}'].InstanceId" --output text
}

# Delete every lab-validation NAT gateway, then release every lab-validation
# Elastic IP that is no longer associated.
lab_delete_nat_gateways() {
    local nats nat
    nats=$(aws ec2 describe-nat-gateways \
        --filter "Name=tag:${LAB_TAG_KEY},Values=${LAB_TAG_VALUE}" "Name=state,Values=pending,available" \
        --query 'NatGateways[].NatGatewayId' --output text)
    for nat in ${nats}; do
        echo "Deleting NAT gateway: ${nat}"
        aws ec2 delete-nat-gateway --nat-gateway-id "${nat}" >/dev/null
    done
    if [[ -n "${nats}" ]]; then
        # shellcheck disable=SC2086
        aws ec2 wait nat-gateway-deleted --nat-gateway-ids ${nats}
    fi
    lab_release_unused_eips
}

# Release every lab-validation Elastic IP that is not associated.
lab_release_unused_eips() {
    local eips eip
    eips=$(aws ec2 describe-addresses \
        --filters "Name=tag:${LAB_TAG_KEY},Values=${LAB_TAG_VALUE}" \
        --query 'Addresses[?AssociationId==null].AllocationId' --output text)
    for eip in ${eips}; do
        echo "Releasing Elastic IP: ${eip}"
        aws ec2 release-address --allocation-id "${eip}"
    done
}
