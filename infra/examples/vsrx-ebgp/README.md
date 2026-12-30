# vSRX eBGP lab

Two vSRX 3.0 nodes running eBGP over one link, each advertising its
loopback:

```text
          10.0.0.0/31
  r1 -------------------- r2
  AS 65001          AS 65002
  1.1.1.1/32      2.2.2.2/32
```

`ge-0/0/0.0` and `lo0.0` are in the security zone `trust`, which allows
inbound BGP and ping. A `trust` to `trust` policy permits all traffic.

Image: `junos-vsrx3-x86-64-21.3R1.9.qcow2`. See `infra/README.md` for how
ec2-setup.sh builds it.

```bash
AWS_PROFILE=<profile> ./infra/ec2-launch.sh --images vsrx
# on the instance:
sudo containerlab deploy -t topology.clab.yml
PYTHONPATH=src python3 -m lab_builder health-check topology.clab.yml
PYTHONPATH=src python3 -m lab_builder validate topology.clab.yml --checks checks.yaml
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
```

Each node uses 2 vCPU and 4 GB. Nodes boot in about 2 minutes.
