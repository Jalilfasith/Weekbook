# Weekbook • From a feature branch to EC2

**Start here.** This change is based on Jalilfasith/Weekbook, feature/intern-portal at e5d3c68. Finish the portal PR and verify database migration 5 on EC2 before turning on delivery. The local cached main was f27e8d7. Check GitHub for the live state. The original checkout, running containers, volumes, domain, IAM and repository settings were not changed.

## 1. What you already run

The source review covered the tracked file list, workflows, Dockerfiles, Compose model, Nginx site, application and tests, deployment scripts and existing operating instructions. No production host inspection was available.

| Component | Observed behavior |
|---|---|
| Browser | web/index.html, style.css, app.js. Plain JavaScript hashes and fetch. No React build, npm manifest or frontend framework. Node runs simulated route checks. |
| Edge | Ubuntu Nginx, DuckDNS and TLS are reported by the operator. Host site, certificate, EC2 IP, subnet, IAM profile, SSM status, CPU and firewall are unverified. |
| Compose web | weekbook-web-1 normally binds 127.0.0.1:8181 to 8080. nginx:stable-alpine serves static assets, applies CSP and proxies /api/ through Docker DNS 127.0.0.11 to api:8000. |
| Compose api | weekbook-api-1 normally runs Python 3.13 slim and Gunicorn 23.0.0 as UID 10001. Plain WSGI app:application. Startup initializes SQLite. /api/health queries the database. No public API port. |
| Persistence | Named journal volume normally weekbook_journal at /data, SQLite /data/weeks.sqlite3. Includes accounts, sessions, photos, requests, learning records and resources. DB_PATH can override the Python default but current Compose does not set it. |
| Runtime | Both services restart unless stopped. API uses Python urllib against local port 8000. Web uses wget against / on 8080 and depends on healthy API. Each polls every 5 seconds with 3-second timeout and 10 retries. |
| Configuration | REGISTRY defaults to weekbook, TAG to local, WEB_PORT to 8181, COOKIE_SECURE to true. Existing image interpolation supports ECR without changing Compose. Existing admin and intern passwords are bootstrap inputs only. |
| Existing automation | ci.yml ran on PRs and main pushes. parallel-ci and sequential-ci demonstrate job scheduling, runner-comparison compares hosts, aws-connection and aws-ecr-self-hosted manually publish via AWS key secrets. Those five manual workflows remain intact. |
| Previous release | deploy-portal.sh builds on EC2 with backups. update-after-ci.sh polls gh then uses SSH, a previous IP and an obsolete HTML marker. Neither is called by this pipeline. Avoid mixing manual builds and managed deployments. |

### Architecture

```mermaid
flowchart TD
  F[Feature push] --> C[CI on branch]
  F --> P[Feature PR to main]
  P --> Q[CI on proposed merge]
  Q --> R[Required check and reviews]
  R --> M[Merge to main]
  M --> T[CI on merged SHA]
  T --> G[PR provenance and main freshness]
  G --> A[Protected production environment]
  A --> B[Build and scan both images]
  B --> O[GitHub OIDC to AWS STS]
  O --> E[ECR immutable image pairs]
  O --> S[Restricted SSM command or SSH]
  S --> H[EC2 release script]
  E --> H
  H --> D[Compose and existing SQLite volume]
  D --> V[Local and public probes]
  V -->|Failure| X[Restore previous images]
  V -->|Healthy| Y[Record deployed SHA]
```

## 2. Prepare and run CI first

Allow a quiet maintenance window for the first release. A single EC2 host can briefly interrupt requests during container replacement. No new workload is live until the repository changes are merged and the opt-in switch is enabled.

1. Merge feature/intern-portal through its own reviewed PR if it has not merged. Use its existing portal deployment guide to complete v5 once. Never force-push or overwrite local edits.
2. Download Weekbook-CICD.patch. The ZIP is an alternative copy of the changed files and guide. Do not apply both.
3. On your laptop, inspect status and stop if there are uncommitted edits. Run the following in the original repository.

```bash
cd ~/Desktop/weekbook
git status -sb
git fetch origin
git switch main
git pull --ff-only origin main
test -f api/test_workspace.py && grep 'version=5' api/app.py
git switch -c feature/weekbook-cicd
git apply --check ~/Downloads/Weekbook-CICD.patch && git apply ~/Downloads/Weekbook-CICD.patch
git diff --stat
docker compose config -q
python3 ops/test-pipeline.py
git add .github/workflows/ci.yml ops scripts/smoke.py
git diff --cached --stat
git commit -m "Validate feature pushes and PRs with Weekbook CI"
git push -u origin feature/weekbook-cicd
```

Open https://github.com/Jalilfasith/Weekbook/compare/main...feature/weekbook-cicd and create the PR. The first commit intentionally leaves cd.yml unstaged. In Actions → Weekbook CI open check. Inspect source policy, runtime, tests, Docker validators, security and Nginx smoke. Wait for green hosted CI before adding CD. Keep ENABLE_CD unset or false.

```bash
git add .github/workflows/cd.yml
git commit -m "Gate production releases on merged main CI and AWS OIDC"
git push
```

Review the new run and merge through GitHub after all requirements pass. A repository-level workflow on the default branch must exist before workflow_run can listen. Do not count on the installation PR as the first release. Use a new reviewed change after the AWS setup.

### GitHub rules and auto-merge

- Settings → General → confirm main is the default branch. Under Pull Requests enable merge commits or squash merging. Prefer squash or merge commits so GitHub exposes an exact merge_commit_sha. Avoid rebase and merge queues with this version. Queues require a separate merge_group design.
- Settings → Rules → Rulesets → New branch ruleset, or edit the active rule for main. Set Active, target main, require a pull request, require the branch to be up to date, require status checks and select the actual **check** from Weekbook CI with GitHub Actions as source. Preserve existing required checks. Do not require Weekbook CD on PRs. Block force pushes and deletion and restrict bypass. Keep existing review requirements. Use independent reviewers for workflows, ops, Dockerfiles and Compose. A sole maintainer cannot approve their own PR.
- If available, add a ruleset requiring the trusted workflow or code-owner review. A change can otherwise modify its own workflow. Invite a real reviewer before enforcing mandatory review. The CI source guard rejects forks and non-feature branches by design.
- Settings → General → Pull Requests → Allow auto-merge. On each eligible feature PR choose Enable auto-merge and a permitted method while checks are pending. This opts in one PR only. If already green, use the ordinary approved merge button. Plan, permissions and repository visibility affect available controls. No write token or bot merges PRs here.
- Settings → Actions → General → set default token permissions to read. Check the actions allowlist. Disable the two legacy ECR workflows in Actions when retiring static keys. Inventory other consumers before revoking old keys in IAM and removing AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY from GitHub. Restrict self-hosted runners separately. Do not run untrusted PRs on EC2.

## 3. Verify the actual host before configuration

Connect with your existing EC2 console session. These are inspection commands. Review output privately. Do not post full environment files or secrets.

```bash
uname -m
docker compose version
docker ps --format '{{.Names}} {{.Status}} {{.Ports}}'
docker inspect weekbook-api-1 -f '{{range .Mounts}}{{println .Name .Destination}}{{end}}'
DIR=$(docker inspect weekbook-api-1 -f '{{index .Config.Labels "com.docker.compose.project.working_dir"}}')
echo "$DIR"
cd "$DIR"
git status -sb
docker compose exec -T api python -c 'import app; print(app.DB,app.connect().execute("select max(version) from schema_migrations").fetchone()[0])'
sudo nginx -t
sudo nginx -T 2>/dev/null | grep -E 'server_name .*weekbook|proxy_pass .*8181'
curl -fsS http://127.0.0.1:8181/api/health
curl -fsS https://weekbook.duckdns.org/api/health
df -h /var/lib/docker /var/lib
command -v aws jq curl python3 flock
sudo systemctl is-active amazon-ssm-agent || sudo snap services amazon-ssm-agent
```

Expected x86_64, standard web and api services, mount weekbook_journal at /data, schema 5, healthy HTTPS. A different volume, additional overrides, ARM CPU, custom database path or extra services needs a reviewed adaptation. Do not change project names to bypass these checks. Production assumes the tracked Compose file without override files. Install missing jq, curl, util-linux and Python with apt, and AWS CLI v2 using the official installer. Confirm sudo aws --version. Keep the existing TLS server, proxy and loopback mapping.

## 4. AWS and ECR

Use an AWS administrator session such as CloudShell for setup, never a permanent key in CI. Use the EC2 console region and instance ID. In GitHub Settings → Actions → General inspect OIDC subject configuration. On an authenticated laptop, obtain stable IDs with the command below. If gh is unauthenticated, use gh auth login and the browser flow.

```bash
gh api repos/Jalilfasith/Weekbook --jq '[.owner.login,.owner.id,.name,.id]'
```

Select the actual subject format. Traditional subject is repo:Jalilfasith/Weekbook:environment:production. Immutable format is repo:Jalilfasith@OWNER_ID/Weekbook@REPO_ID:environment:production. GitHub introduced the immutable default for newly created repositories from July 15, 2026. Renames and opt-ins may change it. Confirm in the settings or review a non-secret subject from the failed STS assumption. Do not use a wildcard or copy the example IDs. The environment replaces the branch portion of the default subject. Enforce main in GitHub environment restrictions.

Upload ops/aws/generate.py to CloudShell as generate.py, or run it from an authenticated administrator workstation with Python 3. Set actual values first.

```bash
export REGION='REPLACE_WITH_EC2_REGION'
export INSTANCE='REPLACE_WITH_INSTANCE_ID'
export ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
export SUBJECT='REPLACE_WITH_EXACT_PRODUCTION_SUBJECT'
export AWS_DEFAULT_REGION="$REGION"
aws ec2 describe-instances --instance-ids "$INSTANCE" --query 'Reservations[].Instances[].[InstanceId,Architecture,State.Name,IamInstanceProfile.Arn]'
python3 generate.py
cd ~/weekbook-policies
ls
```

The generator validates the inputs and creates five policy/document files. Review them. In IAM → Identity providers add OpenID Connect provider https://token.actions.githubusercontent.com with audience sts.amazonaws.com only if absent. Confirm the existing provider supports that audience. In ECR → Private registry inspect weekbook/api and weekbook/web first. For absent repositories run each applicable command once.

```bash
aws ecr create-repository --repository-name weekbook/api --image-tag-mutability IMMUTABLE --image-scanning-configuration scanOnPush=true
aws ecr create-repository --repository-name weekbook/web --image-tag-mutability IMMUTABLE --image-scanning-configuration scanOnPush=true
aws ecr describe-repositories --repository-names weekbook/api weekbook/web --query 'repositories[].[repositoryUri,imageTagMutability]'
```

Confirm IMMUTABLE for both and avoid exclusions for release tags. Do not silently change other users’ repositories. The legacy ECR_REPOSITORY variable does not control this setup. ECR stores a SHA tag and vRUN-ATTEMPT tag per built image. Trivy runs synchronously before upload. ECR scan-on-push is an additional asynchronous signal. Retain known-good releases and plan storage costs.

### Instance profile and SSM

1. Inspect the attached EC2 instance role. Keep its existing access. If absent, create a role with EC2 as the trusted service and attach the instance profile through EC2 → Actions → Security → Modify IAM role. Review impact when a role is shared.
2. Add instance-pull.json as an inline policy to that role. For SSM attach AmazonSSMManagedInstanceCore or an approved equivalent. Use an active, updated SSM Agent. The instance must have outbound HTTPS to SSM, ssmmessages and applicable regional endpoints, ECR API, ECR registry and S3 layer storage, plus DNS and the public health URL. Private subnets may need endpoints or NAT. SSM requires no inbound SSH.
3. Verify the instance is Online from CloudShell. On EC2 run sudo aws sts get-caller-identity and check that it uses the intended instance role. Avoid stored CLI credentials. If SSM is unavailable use the SSH section instead.

```bash
aws ssm describe-instance-information --filters "Key=InstanceIds,Values=$INSTANCE" --query 'InstanceInformationList[].[InstanceId,PingStatus,AgentVersion]'
aws ssm create-document --name WeekbookRelease --document-type Command --document-format JSON --content file://document.json
aws iam create-role --role-name WeekbookProduction --assume-role-policy-document file://trust.json
aws iam put-role-policy --role-name WeekbookProduction --policy-name WeekbookDelivery --policy-document file://github-ssm.json
aws iam get-role --role-name WeekbookProduction --query Role.Arn --output text
```

Use create commands only for new resources. Review existing names, trust and policies before modifying anything. Document version 1 allows deploy, rollback or rehearse and exactly 40 lowercase hex characters. Only the trusted root-installed host program runs. The GitHub role cannot send arbitrary shell commands or edit the document. GetCommandInvocation and ECR authentication need wildcard resource scope. The former can read other command results where known, so avoid secrets in command output. Restrict document editing, ECR writers and the host role. Require IMDSv2 and restrict container metadata access where compatible.

### Production environment

Settings → Environments → New environment → production. Under deployment branches and tags select only branch main, with no tag rule. Add required reviewers where available, prevent self-review with a second approver and restrict bypass. Review deployment diffs before approving. Without a reviewer rule, a qualified merge deploys automatically once enabled. If your plan cannot protect this environment, keep CD disabled until equivalent protections exist.

| Scope | Key | Value |
|---|---|---|
| Repository Actions variable | ENABLE_CD | false while setting up, then true |
| Production variable | AWS_ACCOUNT_ID | Actual 12 digits |
| Production variable | AWS_REGION | EC2 and ECR region |
| Production variable | AWS_ROLE_ARN | WeekbookProduction ARN from IAM |
| Production variable | EC2_INSTANCE_ID | The approved i-… identifier |
| Production variable | DEPLOY_TRANSPORT | ssm or ssh |
| SSH only variable | SSH_HOST | Reachable EC2 DNS name without scheme |
| SSH only secret | WEEKBOOK_DEPLOY_KEY | Dedicated private key with original line breaks |
| SSH only secret | WEEKBOOK_KNOWN_HOSTS | Verified hostname and public host key line |

Use Settings → Secrets and variables → Actions → Variables for ENABLE_CD. The other settings belong to the production environment. SSM needs no user-supplied GitHub secret. GH_TOKEN in the workflow is the ephemeral GitHub job token. IAM is AWS’s identity and permission system. GitHub signs a short-lived OIDC identity assertion. AWS validates issuer, audience and exact subject against trust.json. STS issues temporary credentials. The permissions policy then governs ECR and SSM operations. EC2 separately uses its instance role to authenticate Docker. No laptop PEM or GitHub AWS credentials are forwarded to EC2.

## 5. Install the trusted release program once

After the pipeline PR is merged and the server already runs portal v5, in the existing clean EC2 main checkout run the following. Confirm there are no local application changes you need to keep. Review the scripts before granting root execution. This step installs files and does not restart services.

```bash
git status -sb
git pull --ff-only origin main
sudo bash ops/install-host.sh YOUR_12_DIGIT_ACCOUNT YOUR_REGION
sudo ls -l /etc/weekbook /usr/local/sbin/weekbook-release
```

The installer captures the actual loopback port and existing volume. It refuses unknown storage, schema, architecture or previous installation. It copies the reviewed Compose and probe files under /etc/weekbook. Docker Compose uses project weekbook, the host port and secure cookies with --no-build --pull never after an explicit pull. Host source files no longer need a git pull for an application release. Keep using the original checkout for reviewing future infrastructure changes. If compose.yaml changes, compare and update the trusted copy under change control before releasing. Host scripts are intentionally not overwritten by each new release.

### Optional SSH transport

Use only if SSM cannot be enabled. Select github-ssh.json in place of github-ssm.json, skip document creation and set DEPLOY_TRANSPORT=ssh. Use a dedicated static-egress hosted runner or approved private runner able to reach port 22. The default hosted runner may have no permitted route. For a dedicated runner change only release.runs-on, review its isolation, and install Docker, AWS CLI v2, gh, jq, curl and Bash. Never open SSH to the whole internet or run untrusted PRs there.

On your laptop create a new key solely for this forced command. Store the private half as a protected environment secret, never in Git. Use a dedicated noninteractive key with no passphrase for this workflow. Transfer only the public half through a trusted console.

```bash
ssh-keygen -t ed25519 -f ~/.ssh/weekbook-release -C weekbook-release
cat ~/.ssh/weekbook-release.pub
```

On the instance create an unprivileged wbdeploy account without Docker group access. These steps assume a new account. Check for name collisions first.

```bash
sudo adduser --disabled-password --gecos '' wbdeploy
sudo install -o root -g root -m 755 ops/ssh-gate /usr/local/sbin/weekbook-ssh-gate
sudo install -d -m 700 -o wbdeploy -g wbdeploy /home/wbdeploy/.ssh
sudoedit /home/wbdeploy/.ssh/authorized_keys
```

Put this single line in that new file, replacing the public key placeholder with the full public line.

```text
restrict,command="/usr/local/sbin/weekbook-ssh-gate" ssh-ed25519 REPLACE_PUBLIC_KEY_BODY weekbook-release
```

```bash
sudo chmod 600 /home/wbdeploy/.ssh/authorized_keys
sudo chown wbdeploy:wbdeploy /home/wbdeploy/.ssh/authorized_keys
sudo visudo -f /etc/sudoers.d/weekbook-release
```

Add exactly this sudoers rule. The root script validates all arguments again.

```text
wbdeploy ALL=(root) NOPASSWD: /usr/local/sbin/weekbook-release
```

Through the trusted EC2 console run sudo cat /etc/ssh/ssh_host_ed25519_key.pub. Prefix the public key with the exact SSH_HOST followed by a space for WEEKBOOK_KNOWN_HOSTS. Verify the fingerprint independently. Never paste private host keys. The SSH client checks known_hosts and never silently falls back from SSM.

## 6. Release, recovery and operating limits

Set ENABLE_CD=true only after green hosted CI, reviewed permissions, a verified historical backup, v5 and the host installation. Make a new feature PR. With a production reviewer, the release waits for approval. GitHub must be allowed to recreate the two service containers. Their writable layers are replaced and there may be brief downtime. No volume-removal command is used. If you do not approve this action leave delivery disabled.

The main CI SHA must still be main, associated with a merged feature PR to main, and current again after approval and before remote invocation. A newer commit may land while a release is already running. Job concurrency and a host flock prevent overlapping releases. The next qualifying run supersedes the previous one. The host verifies an existing healthy baseline, checks labels and mount identity, saves both current image IDs as local rollback tags, creates an online SQLite backup under /var/lib/weekbook-release/SHA and checks integrity. It then runs Compose, inspects running image IDs, probes localhost and HTTPS, and checks the unauthenticated admin endpoint for 401. The runner repeats public checks independently. Health probes check the public content and status. They do not bypass DNS or disable TLS validation.

An activation failure writes local container logs to failure.log and restores the previous pair. A separate runner probe failure requests rollback of only the recorded active SHA. Both cases fail the workflow even if recovery succeeds. A transport timeout is ambiguous. Inspect SSM command history and the server before retrying. No automatic SQLite restore occurs. New data could otherwise be overwritten. Only backward-compatible schema changes are eligible for this design. Migration 5 is the current baseline. A new schema needs separate migration planning, testing and recovery approval. Backup files contain personal and signing data. Encrypt the EBS volume, copy backups to approved encrypted storage, set retention and monitor free space. Do not prune rollback tags blindly.

Manual recovery on the host after verifying the target SHA and obtaining change approval:

```bash
sudo cat /var/lib/weekbook-release/current
sudo ls -lt /var/lib/weekbook-release
sudo /usr/local/sbin/weekbook-release rollback REPLACE_WITH_CURRENT_FULL_SHA
```

Use only the SHA whose deployment you are undoing. The host verifies that it is still current. This recreates the two services with prior images. A rolled-back or partially attempted SHA is blocked from automatic reuse. Resolve the problem and create a fresh reviewed commit. For database corruption preserve the current volume first, stop writes and use a separately approved recovery procedure. Never copy SQLite onto a live database.

## 7. Thirteen practice tests

Run this lab after installing the workflows, protecting main and preparing the production environment. Keep a reviewer gate on the first rollout. If production is not approved, leave ENABLE_CD=false and stop at test 8.

1. **Feature branch.** Create a small, visible change from the latest main. Run the example once. It updates only the title in the HTML. The application may replace the browser title after loading, so check the raw HTML in test 12.

```bash
git switch main
git pull --ff-only origin main
git switch -c feature/delivery-lab
sed -i 's|<title>Weekbook|<title>Weekbook Delivery Lab|' web/index.html
git diff web/index.html
git add web/index.html
git commit -m "Identify the delivery lab in the HTML title"
```

2. **Push.** Run git push -u origin feature/delivery-lab. Expect a push CI run, no deployment.
3. **PR.** Open https://github.com/Jalilfasith/Weekbook/compare/main...feature/delivery-lab and create the PR to main. Keep auto-merge off until the negative test finishes.
4. **Observe.** Open Actions → Weekbook CI. Check the event labels and tested SHAs. Both push and PR jobs should be present. Examine the check logs and timings.
5. **Make CI fail safely.** Commit the following temporary failing Python test to the lab branch only. Confirm the unit test fails and GitHub disables merging because the required check is red. If merging remains possible, fix the rule before continuing.

```bash
test "$(git branch --show-current)" = feature/delivery-lab && test ! -e api/test_delivery_lab.py && (
  set -e
  printf '%s\n' 'import unittest' 'class DeliveryLab(unittest.TestCase):' '    def test_block(self):' '        self.fail("Intentional CI exercise")' > api/test_delivery_lab.py
  git add api/test_delivery_lab.py
  git commit -m "Lab only - prove required checks block a bad change"
  git push
)
```

6. **Fix it.** Confirm git log -1 shows the intentional failure commit on feature/delivery-lab, then run git revert --no-edit HEAD and git push. This records a new commit and preserves history.
7. **Verify.** Confirm check turns green, all other required checks pass and the PR diff contains only the intended title change. Inspect the Docker build, Trivy and Nginx smoke steps. Resolve review comments.
8. **Merge.** Use the GitHub approval or opt-in auto-merge path. Copy the merged commit SHA from main. Do not use the feature SHA or the PR test merge SHA.
9. **CD.** Watch main push CI first. When green, locate Weekbook CD and inspect eligible. Review release SHA, source diff and target, then approve the environment if prompted. A skipped release means check the enable variable and trigger conditions.
10. **ECR.** In CloudShell set SHA to the full main SHA from test 8. The two images normally have different digests, but each should show the same SHA tag and release alias.

```bash
export SHA=REPLACE_WITH_40_CHARACTER_MERGE_SHA
for name in api web; do
  aws ecr describe-images --region "$REGION" --repository-name "weekbook/$name" --image-ids imageTag="$SHA" --query 'imageDetails[0].[imageDigest,imageTags]'
done
```

11. **EC2.** Review Systems Manager → Run Command → command history. In SSH mode use the release job log. On the instance verify both labels, image references and mount. The deployment script already checks actual image IDs against the local tags.

```bash
sudo cat /var/lib/weekbook-release/current
for service in api web; do
  docker inspect "weekbook-$service-1" -f '{{.Config.Image}} {{index .Config.Labels "org.opencontainers.image.revision"}} {{.State.Health.Status}}'
done
docker inspect weekbook-api-1 -f '{{range .Mounts}}{{println .Name .Destination}}{{end}}'
```

12. **Public domain.** From the laptop run the probe and inspect the HTML. Open the site in a private window, use Mentor View and check a known published week. Verify the admin redirect, sign-in, logout and existing data. Do not create test records on production.

```bash
bash ops/probe.sh https://weekbook.duckdns.org
curl -fsS https://weekbook.duckdns.org/ | grep -F 'Weekbook Delivery Lab'
```

13. **Safe failure rehearsal.** On your laptop with Bash, jq, flock and Python 3 run python3 ops/test-pipeline.py. It substitutes mock Docker, AWS, HTTP and GitHub commands, uses temporary SQLite data and deliberately makes the candidate probe fail. Expect a nonzero deployment result inside the test, followed by old-image activation. The outer test should pass. It also simulates stale rollback refusal and an independent external rollback. No cloud credentials or network are required. For a real integration rehearsal use a separate staging instance, synthetic volume, separate domain, protected environment and isolated IAM role. Do not break production health checks to practise.

## 8. Read the moving parts

| Pair | Meaning in this repository |
|---|---|
| CI / CD | CI tests candidate code. CD publishes and installs a qualified main release. |
| Workflow / job | A workflow is a YAML event handler. CD has two jobs, eligible and release. |
| Job / step | A job receives a runner. Its steps share files and Docker state, while each run gets a separate shell. Use env, GITHUB_ENV or explicit outputs for data that must cross step boundaries. |
| Hosted / self-hosted | Hosted runners are fresh VMs managed by GitHub. Self-hosted machines need patching, credential isolation and cleanup. Both new workflows use hosted runners by default. |
| Image / container | An image is the packaged filesystem and launch settings. Containers are running instances. The database belongs on the existing journal volume. |
| ECR / Docker Hub | ECR holds your private releases under IAM. Docker Hub supplies public Python, Nginx and scanner images. |
| Build / deployment | Build converts Dockerfile plus context into image layers. Deployment selects and runs an exact pair of images on the server. |
| Feature / main | feature/* isolates work. Protected main is the release source. |
| PR / merge | A PR proposes and tests the change. Merge updates main and generates a separate CI event. |
| Secret / variable | A variable stores non-secret configuration. Secrets store sensitive inputs. Avoid printing either credentials or entire env dumps. |
| OIDC / IAM keys | OIDC exchanges a signed job identity for expiring STS credentials. A permanent access key persists until revoked and must be rotated. |
| Job order / step order | Jobs can run in parallel unless needs creates an edge. Steps within check run in order. A jobs dependency cannot refer directly to another workflow, so CD listens for completion of CI. |

### YAML grammar in the actual files

name labels a workflow or step. on maps triggers. branches filters the pushed ref or the PR base. jobs maps identifiers to runner definitions. runs-on selects a machine. steps is an ordered list indicated by dashes. uses delegates to a versioned action. with supplies action-specific inputs. run starts a shell. The pipe preserves newlines, while the folded greater-than form joins condition lines. permissions scopes GITHUB_TOKEN and OIDC issuance. env defines process variables. The dollar-double-brace form is evaluated by Actions. A dollar sign followed by a name inside Bash expands the shell variable at execution time. vars, secrets, github and env are distinct contexts. needs makes release depend on eligible. if decides whether to execute. The equality operator compares values, double ampersand requires both conditions and failure() overrides ordinary success-only step scheduling. concurrency serializes release jobs. Use spaces, not tabs. Keep each child aligned with siblings. A CI-only credential is generated in the smoke script and masked. Neither CI nor its build contexts need production passwords.

## 9. Troubleshooting

| Symptom | Check and fix |
|---|---|
| Patch fails | Compare git log -1 and git status to e5d3c68. Finish the portal merge first. Never force a partial patch. |
| Required check remains pending | Check the selected check name and GitHub Actions source, target main, branch source, stale reviews and any merge queue. Do not require a CD job on a PR. |
| No auto-merge button | Confirm repository setting, write access and pending requirements. If already eligible, use a reviewed merge. |
| CI dependency or image failure | Read the specific finding. Update the affected package or base image in a reviewed feature PR. A DB download error is a scanner failure. Retry after connectivity returns. Do not disable the gate. |
| Docker socket denied | On EC2 verify the approved operator and Docker service. The host release program runs as root. Do not make the socket world writable. |
| CD skipped | Verify default branch, exact CI name and path, successful main push, same source repository, repository variable true, merged PR metadata and current main. An old SHA should stay skipped or fail. |
| AWS AssumeRole denied | Compare role ARN, exact sub including immutable IDs, audience, provider and production environment. Do not broaden trust. |
| ECR access denied | Check role, region, account, repository names, instance profile and token. Inspect an immutable tag conflict before retrying. The same SHA can rebuild differently if bases changed. Use a fresh reviewed commit. |
| SSM offline or timeout | Check agent, 443, instance profile, region, target and document version. Look up the printed command ID. Never assume timeout means nothing happened. |
| SSH host failure | Confirm source network reachability, verified host key, dedicated account, private key formatting, forced command and sudoers. Never disable host key checking. |
| Drift or volume mismatch | Compare sha256sum compose.yaml and sudo sha256sum /etc/weekbook/compose.yaml. Inspect Docker mounts. Review the change separately. Do not rename volumes. |
| 502 or bad HTTPS | Compare curl on 127.0.0.1:8181 and the domain. Check sudo nginx -t, DNS, TLS, reverse proxy and docker logs --tail 60 weekbook-api-1. Avoid printing sensitive logs to public jobs. |
| Rollback failed | Keep the journal volume and release directory intact. Check available disk, backup, previous image tags and service logs. Public outages can fail both old and new probes. Stop automatic releases until diagnosed. |

## 10. Verification and references

Local evidence covers the existing 37 Python tests, 23 simulated JavaScript routes, Compose configuration, YAML parsing, shell syntax, ShellCheck, sample IAM generation, mock merge eligibility and rollback. The local Python interpreter differs from the pinned hosted runtime. The Docker daemon, live AWS account, GitHub settings, hosted scans, external HTTP and a real release were not verified. Version references are explicit, but action major tags, pipx tools and base images can move. For stricter reproducibility review and pin full action commits and image digests, lock dependencies and automate updates. Check AWS and GitHub usage costs before enabling repeated builds.

- [GitHub OIDC subject formats](https://docs.github.com/en/actions/reference/security/oidc)
- [GitHub auto-merge controls](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-auto-merge-for-pull-requests-in-your-repository)
- [GitHub workflow events](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#workflow_run)
- [ECR push IAM actions](https://docs.aws.amazon.com/AmazonECR/latest/userguide/image-push-iam.html)
- [ECR login](https://docs.aws.amazon.com/cli/latest/reference/ecr/get-login-password.html)
- [Systems Manager Run Command](https://docs.aws.amazon.com/cli/latest/reference/ssm/send-command.html)
- [SSM Agent connectivity](https://docs.aws.amazon.com/systems-manager/latest/userguide/troubleshooting-ssm-agent.html)
- [AWS CLI installation](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html)
- [AWS credentials action releases](https://github.com/aws-actions/configure-aws-credentials/releases)
- [Trivy releases](https://github.com/aquasecurity/trivy/releases)
