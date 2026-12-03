# IOS XRv, IOS XRv 9000, and ASAv eBGP lab

Three nodes, each in its own AS, running eBGP over directly connected
links:

```text
          10.0.12.0/30            10.0.13.0/30
  xrv9k ---------------- xrv ---------------- asa
  AS 65002             AS 65001             AS 65003
  2.2.2.2/32           1.1.1.1/32
```

Images: `iosxrv-k9-demo-6.0.1`, `xrv9k-fullk9-x-6.0.1`, and
`asav952-204`. See `infra/README.md` for how ec2-setup.sh builds them.

Launch with the three images and deploy:

```bash
AWS_PROFILE=<profile> ./infra/ec2-launch.sh --images asav,xrv,xrv9k
# on the instance:
sudo containerlab deploy -t topology.clab.yml
PYTHONPATH=src python3 -m lab_builder health-check topology.clab.yml
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
```

The nodes fit on the default m8i.2xlarge: XRv9k uses containerlab's
default 2 vCPU / 16 GB, XRv 1 vCPU / 3 GB, and ASAv 1 vCPU / 2 GB.
Bootstrap takes about 3 minutes for XRv and ASAv and 7 minutes for XRv9k,
after which all three BGP sessions are Established.
