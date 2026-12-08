## CI • complete workflow

```yaml
name: Weekbook CI
on:
  push:
    branches: [main, 'feature/**']
  pull_request:
    branches: [main]
permissions:
  contents: read
jobs:
  check:
    runs-on: ubuntu-24.04
    timeout-minutes: 30
    env:
      COMPOSE_PROJECT_NAME: wbci
      REGISTRY: weekbook
      TAG: ci
      COOKIE_SECURE: 'true'
    steps:
      - name: Require a same-repository feature branch for PRs
        if: github.event_name == 'pull_request'
        env:
          SOURCE: ${{ github.head_ref }}
          SOURCE_REPO: ${{ github.event.pull_request.head.repo.full_name }}
        run: '[[ "$SOURCE" == feature/?* && "$SOURCE_REPO" == "$GITHUB_REPOSITORY" ]]'
      - uses: actions/checkout@v5
        with:
          persist-credentials: false
      - uses: actions/setup-python@v6
        with:
          python-version: '3.13'
      - uses: actions/setup-node@v5
        with:
          node-version: '22'
      - name: Install and validate API requirements
        run: |
          python -m pip install -r api/requirements.txt
          python -m pip check
      - name: Lint and test
        run: |
          pipx run ruff check --select E9,F63,F7,F82 api/
          pipx run bandit -r api/app.py api/excel_import.py -lll
          node --check web/app.js
          node scripts/test-routes.cjs
          python -m unittest discover -s api -v
          python ops/test-pipeline.py
      - name: Validate Compose and Dockerfiles
        run: |
          docker compose config -q
          docker buildx build --check api
          docker buildx build --check web
      - name: Build both services
        run: docker compose build --pull api web
      - name: Audit dependencies and images
        run: bash ops/scan.sh
      - name: Test through Nginx on disposable data
        run: bash ops/smoke.sh
      - name: Diagnose failures
        if: failure()
        run: docker compose logs --no-color --tail 60
```

### Every line explained

**01**  `name: Weekbook CI`
Give this workflow a stable name. CD listens for this exact string.

**02**  `on:`
Declare the events that create runs.

**03**  `push:`
Handle persistent branch updates.

**04**  `branches: [main, 'feature/**']`
Match main and any nested feature/ branch. ** also matches slashes.

**05**  `pull_request:`
Handle pull request activity such as opening, reopening or adding commits.

**06**  `branches: [main]`
Filter the PR’s target branch. The source is checked below.

**07**  `permissions:`
Limit GitHub’s temporary repository token.

**08**  `contents: read`
Permit source reads. Unlisted write permissions are disabled.

**09**  `jobs:`
Start the job map. Independent jobs can run concurrently.

**10**  `check:`
Keep the existing check identifier so branch rules can select it.

**11**  `runs-on: ubuntu-24.04`
Allocate a fresh GitHub-hosted Ubuntu 24.04 VM.

**12**  `timeout-minutes: 30`
Stop a stuck CI job after 30 minutes.

**13**  `env:`
Set values shared by all steps of this job.

**14**  `COMPOSE_PROJECT_NAME: wbci`
Separate test containers and volumes from production.

**15**  `REGISTRY: weekbook`
Use local image names weekbook/api and weekbook/web.

**16**  `TAG: ci`
Use the ci tag for this disposable runner.

**17**  `COOKIE_SECURE: 'true'`
Keep secure cookies on during unit tests. Only smoke.sh switches to loopback HTTP.

**18**  `steps:`
Execute these list entries in order on the same VM.

**19**  `- name: Require a same-repository feature branch for PRs`
Label the PR source policy in the run log.

**20**  `if: github.event_name == 'pull_request'`
Evaluate this condition on GitHub. Skip the source check on push events.

**21**  `env:`
Scope branch metadata to this step.

**22**  `SOURCE: ${{ github.head_ref }}`
Use the PR source branch as data, avoiding direct interpolation into Bash.

**23**  `SOURCE_REPO: ${{ github.event.pull_request.head.repo.full_name }}`
Get the owner/repository of the contributor’s branch.

**24**  `run: '[[ "$SOURCE" == feature/?* && "$SOURCE_REPO" == "$GITHUB_REPOSITORY" ]]'`
Bash requires both a nonempty feature/ suffix and the same repository. A failed comparison exits nonzero.

**25**  `- uses: actions/checkout@v5`
Use GitHub checkout to fetch the event revision into the runner workspace.

**26**  `with:`
Pass inputs to checkout.

**27**  `persist-credentials: false`
Remove stored Git authentication after checkout. Later commands do not need Git write access.

**28**  `- uses: actions/setup-python@v6`
Select the GitHub-maintained Python setup action.

**29**  `with:`
Supply Python configuration.

**30**  `python-version: '3.13'`
Quote the version to preserve the exact 3.13 series used in the API Dockerfile.

**31**  `- uses: actions/setup-node@v5`
Provision Node for JavaScript validation and the simulated DOM tests.

**32**  `with:`
Supply Node configuration.

**33**  `node-version: '22'`
Select Node 22. The production web service remains Nginx.

**34**  `- name: Install and validate API requirements`
Show dependency failures under a separate step name.

**35**  `run: |`
The vertical bar preserves newlines in a single shell script.

**36**  `python -m pip install -r api/requirements.txt`
Install the project’s API dependency list into the selected Python environment.

**37**  `python -m pip check`
Ask pip to detect broken or incompatible installed dependencies.

**38**  `- name: Lint and test`
Group the source checks so a failure stops the build.

**39**  `run: |`
Run a multiline shell script with GitHub’s default Linux fail-fast behavior.

**40**  `pipx run ruff check --select E9,F63,F7,F82 api/`
Use pipx to run the repo’s Ruff error families in an isolated tool environment.

**41**  `pipx run bandit -r api/app.py api/excel_import.py -lll`
Check production Python for high-severity Bandit findings. The manual labs also inspect medium severity.

**42**  `node --check web/app.js`
Parse the browser JavaScript without launching a browser.

**43**  `node scripts/test-routes.cjs`
Execute the repo’s navigation tests with a simulated DOM and API.

**44**  `python -m unittest discover -s api -v`
Discover Python unittest files under api and print each test name.

**45**  `python ops/test-pipeline.py`
Run the added offline merge, snapshot and rollback tests against mock services.

**46**  `- name: Validate Compose and Dockerfiles`
Name the Docker configuration stage.

**47**  `run: |`
Run the next commands in one shell.

**48**  `docker compose config -q`
Resolve Compose interpolation and validate the resulting model quietly.

**49**  `docker buildx build --check api`
Ask BuildKit to inspect the API Dockerfile using api as the build context.

**50**  `docker buildx build --check web`
Repeat Dockerfile checks for the Nginx frontend.

**51**  `- name: Build both services`
Label the actual image build.

**52**  `run: docker compose build --pull api web`
Build api and web from their existing contexts, refreshing base images.

**53**  `- name: Audit dependencies and images`
Separate security findings from build errors.

**54**  `run: bash ops/scan.sh`
Run Trivy on API files and both local image archives. A nonzero result blocks CI.

**55**  `- name: Test through Nginx on disposable data`
Label the integration step.

**56**  `run: bash ops/smoke.sh`
Start the isolated Compose stack, seed temporary identities and run scripts/smoke.py.

**57**  `- name: Diagnose failures`
Make the log collection step recognizable after a failure.

**58**  `if: failure()`
Override the usual success-only condition and run only after failure.

**59**  `run: docker compose logs --no-color --tail 60`
Print up to 60 lines per disposable service. No production credentials are present.

## CD • complete workflow

```yaml
name: Weekbook CD
on:
  workflow_run:
    workflows: ['Weekbook CI']
    branches: [main]
    types: [completed]
permissions: {}
env:
  SHA: ${{ github.event.workflow_run.head_sha }}
jobs:
  eligible:
    if: >-
      vars.ENABLE_CD == 'true' &&
      github.event.workflow_run.conclusion == 'success' &&
      github.event.workflow_run.event == 'push' &&
      github.event.workflow_run.head_branch == 'main' &&
      github.event.workflow_run.head_repository.full_name == github.repository &&
      github.event.workflow_run.path == '.github/workflows/ci.yml'
    runs-on: ubuntu-24.04
    permissions:
      contents: read
      pull-requests: read
    steps:
      - uses: actions/checkout@v5
        with:
          persist-credentials: false
      - name: Match latest main to a merged feature PR
        env:
          GH_TOKEN: ${{ github.token }}
        run: bash ops/eligible.sh
  release:
    needs: eligible
    concurrency:
      group: weekbook-production
      cancel-in-progress: false
    environment: production
    runs-on: ubuntu-24.04
    timeout-minutes: 50
    permissions:
      contents: read
      pull-requests: read
      id-token: write
    env:
      ACCOUNT: ${{ vars.AWS_ACCOUNT_ID }}
      AWS_REGION: ${{ vars.AWS_REGION }}
      INSTANCE: ${{ vars.EC2_INSTANCE_ID }}
      TRANSPORT: ${{ vars.DEPLOY_TRANSPORT }}
      REGISTRY: ${{ vars.AWS_ACCOUNT_ID }}.dkr.ecr.${{ vars.AWS_REGION }}.amazonaws.com/weekbook
      TAG: ${{ github.event.workflow_run.head_sha }}
    steps:
      - uses: actions/checkout@v5
        with:
          ref: ${{ env.SHA }}
          persist-credentials: false
      - name: Check approval freshness and build both images
        env:
          GH_TOKEN: ${{ github.token }}
        run: |
          bash ops/eligible.sh
          [[ "$(git rev-parse HEAD)" == "$SHA" ]]
          for service in api web; do
            docker build --pull --label "weekbook.compose=$(sha256sum compose.yaml | awk '{print $1}')" --label "org.opencontainers.image.revision=$SHA" -t "$REGISTRY/$service:$TAG" "$service"
          done
      - name: Scan exact release images
        run: bash ops/scan.sh
      - name: Assume short-lived deployment role
        uses: aws-actions/configure-aws-credentials@v6.3.2
        with:
          role-to-assume: ${{ vars.AWS_ROLE_ARN }}
          aws-region: ${{ env.AWS_REGION }}
          allowed-account-ids: ${{ env.ACCOUNT }}
          role-session-name: weekbook-${{ github.run_id }}
      - name: Push immutable SHA and version tags
        run: bash ops/publish.sh
      - name: Deploy only the current merged commit
        env:
          GH_TOKEN: ${{ github.token }}
          SSH_KEY: ${{ secrets.WEEKBOOK_DEPLOY_KEY }}
          SSH_HOST: ${{ vars.SSH_HOST }}
          SSH_KNOWN_HOSTS: ${{ secrets.WEEKBOOK_KNOWN_HOSTS }}
        run: |
          bash ops/eligible.sh
          bash ops/remote.sh deploy
      - name: Check public HTTPS and request rollback on failure
        env:
          SSH_KEY: ${{ secrets.WEEKBOOK_DEPLOY_KEY }}
          SSH_HOST: ${{ vars.SSH_HOST }}
          SSH_KNOWN_HOSTS: ${{ secrets.WEEKBOOK_KNOWN_HOSTS }}
        run: |
          if ! bash ops/probe.sh https://weekbook.duckdns.org; then
            bash ops/remote.sh rollback
            exit 1
          fi
```

### Every line explained

**01**  `name: Weekbook CD`
Display the delivery workflow separately in Actions.

**02**  `on:`
Declare the event source.

**03**  `workflow_run:`
Listen to a prior workflow instead of racing a second push workflow against CI.

**04**  `workflows: ['Weekbook CI']`
Match the CI workflow’s display name exactly.

**05**  `branches: [main]`
Accept upstream runs whose head branch is main.

**06**  `types: [completed]`
Wait for a terminal result. The eligible job checks that it succeeded.

**07**  `permissions: {}`
Deny repository token permissions by default and grant them job by job.

**08**  `env:`
Provide a value to both jobs.

**09**  `SHA: ${{ github.event.workflow_run.head_sha }}`
Use the commit that actually passed CI. The default workflow_run SHA may be newer.

**10**  `jobs:`
Define two jobs on separate runners.

**11**  `eligible:`
Create the unprivileged eligibility job.

**12**  `if: >-`
Fold the following condition lines into a single expression.

**13**  `vars.ENABLE_CD == 'true' &&`
Require the repository-level on switch. Missing or false leaves CD dormant.

**14**  `github.event.workflow_run.conclusion == 'success' &&`
Reject failed, cancelled and skipped CI runs.

**15**  `github.event.workflow_run.event == 'push' &&`
Require a push run. A PR test result cannot release a candidate.

**16**  `github.event.workflow_run.head_branch == 'main' &&`
Check the upstream head branch again.

**17**  `github.event.workflow_run.head_repository.full_name == github.repository &&`
Require the same repository and reject unrelated fork runs.

**18**  `github.event.workflow_run.path == '.github/workflows/ci.yml'`
Verify the triggering workflow file to guard against another workflow with the same name.

**19**  `runs-on: ubuntu-24.04`
Allocate an isolated eligibility runner.

**20**  `permissions:`
Specify only GitHub API reads for this job.

**21**  `contents: read`
Allow checkout and the current main commit lookup.

**22**  `pull-requests: read`
Allow reading the linked PR and merge metadata.

**23**  `steps:`
Run checkout and policy checks sequentially.

**24**  `- uses: actions/checkout@v5`
Checkout the trusted default branch containing the gate. Main must be the default branch.

**25**  `with:`
Configure checkout.

**26**  `persist-credentials: false`
Avoid saving credentials in the Git config.

**27**  `- name: Match latest main to a merged feature PR`
Name the provenance check.

**28**  `env:`
Pass a token only to this step.

**29**  `GH_TOKEN: ${{ github.token }}`
Authenticate the GitHub CLI with GitHub’s temporary job token.

**30**  `run: bash ops/eligible.sh`
Confirm main still equals the CI SHA and a merged same-repository feature PR produced that SHA.

**31**  `release:`
Define the privileged job.

**32**  `needs: eligible`
Wait for eligible to succeed. A failure or skip blocks this job.

**33**  `concurrency:`
Coordinate releases targeting the same instance.

**34**  `group: weekbook-production`
Use a single production slot for this repository.

**35**  `cancel-in-progress: false`
Allow a running rollout to finish. GitHub may replace a pending run with a newer one.

**36**  `environment: production`
Apply production reviewers, branch restrictions, environment variables and optional secrets.

**37**  `runs-on: ubuntu-24.04`
Start a new hosted VM. No workspace or Docker images are inherited.

**38**  `timeout-minutes: 50`
Bound build, scan, remote execution and verification time.

**39**  `permissions:`
Define the release job’s token scope explicitly.

**40**  `contents: read`
Read the exact tested commit.

**41**  `pull-requests: read`
Read PR metadata again after any approval delay.

**42**  `id-token: write`
Permit requesting an OIDC token. AWS still decides whether to grant credentials.

**43**  `env:`
Set configuration for subsequent release steps.

**44**  `ACCOUNT: ${{ vars.AWS_ACCOUNT_ID }}`
Read the target account as a 12-digit string.

**45**  `AWS_REGION: ${{ vars.AWS_REGION }}`
Use one AWS region for ECR, the instance and the SSM document.

**46**  `INSTANCE: ${{ vars.EC2_INSTANCE_ID }}`
Identify the one managed instance. SSH mode uses the hostname instead.

**47**  `TRANSPORT: ${{ vars.DEPLOY_TRANSPORT }}`
Choose ssm or ssh explicitly. There is no silent fallback.

**48**  `REGISTRY: ${{ vars.AWS_ACCOUNT_ID }}.dkr.ecr.${{ vars.AWS_REGION }}.amazonaws.com/weekbook`
Construct the shared repository prefix. Compose appends /api or /web.

**49**  `TAG: ${{ github.event.workflow_run.head_sha }}`
Use the tested full commit SHA as the deployment tag.

**50**  `steps:`
Start ordered release steps.

**51**  `- uses: actions/checkout@v5`
Fetch the application source into the new runner.

**52**  `with:`
Configure which revision checkout should fetch.

**53**  `ref: ${{ env.SHA }}`
Pin checkout to the upstream tested revision, avoiding a moving branch.

**54**  `persist-credentials: false`
Leave the checkout clean of saved credentials.

**55**  `- name: Check approval freshness and build both images`
Label the second check and build.

**56**  `env:`
Provide the GitHub API token for the freshness check.

**57**  `GH_TOKEN: ${{ github.token }}`
Use a short-lived token rather than a personal access token.

**58**  `run: |`
Run the gate and build in the same shell.

**59**  `bash ops/eligible.sh`
Repeat the check after waiting for a production reviewer.

**60**  `[[ "$(git rev-parse HEAD)" == "$SHA" ]]`
Compare the checked-out Git object to the tested SHA.

**61**  `for service in api web; do`
Iterate over the existing api and web directories.

**62**  `docker build --pull --label "weekbook.compose=$(sha256sum compose.yaml | awk '{print $1}')" --label "org.opencontainers.image.revision=$SHA" -t "$REGISTRY/$service:$TAG" "$service"`
Build each tagged image from its own context. Record the Git revision and Compose checksum so EC2 can reject configuration drift.

**63**  `done`
End the two-service build loop.

**64**  `- name: Scan exact release images`
Label the release security gate.

**65**  `run: bash ops/scan.sh`
Scan the exact locally built candidates before publishing. Base layers may differ from CI.

**66**  `- name: Assume short-lived deployment role`
Label the AWS identity exchange.

**67**  `uses: aws-actions/configure-aws-credentials@v6.3.2`
Use the AWS credentials action at an explicit release to exchange GitHub OIDC for STS credentials.

**68**  `with:`
Pass action inputs rather than shell arguments.

**69**  `role-to-assume: ${{ vars.AWS_ROLE_ARN }}`
Read the approved role ARN from production variables.

**70**  `aws-region: ${{ env.AWS_REGION }}`
Select the same region used in the ECR registry URL.

**71**  `allowed-account-ids: ${{ env.ACCOUNT }}`
Reject credentials for a different AWS account.

**72**  `role-session-name: weekbook-${{ github.run_id }}`
Give the STS session a traceable run identifier visible in CloudTrail.

**73**  `- name: Push immutable SHA and version tags`
Label registry publication.

**74**  `run: bash ops/publish.sh`
Obtain an ECR login, push both SHA tags and add vRUN-ATTEMPT aliases.

**75**  `- name: Deploy only the current merged commit`
Label the last eligibility check and remote deployment.

**76**  `env:`
Limit connection variables to the step.

**77**  `GH_TOKEN: ${{ github.token }}`
Provide the API token to eligible.sh.

**78**  `SSH_KEY: ${{ secrets.WEEKBOOK_DEPLOY_KEY }}`
Optional private key for the restricted SSH account. Leave unset for SSM.

**79**  `SSH_HOST: ${{ vars.SSH_HOST }}`
Optional SSH hostname. Leave unset for SSM.

**80**  `SSH_KNOWN_HOSTS: ${{ secrets.WEEKBOOK_KNOWN_HOSTS }}`
Optional trusted host key record. Never accept an unknown host automatically.

**81**  `run: |`
Run two commands with fail-fast behavior.

**82**  `bash ops/eligible.sh`
Reject a superseded main commit before contacting EC2.

**83**  `bash ops/remote.sh deploy`
Send the deploy operation and SHA. Wait for a terminal remote result.

**84**  `- name: Check public HTTPS and request rollback on failure`
Label the independent external HTTPS verification.

**85**  `env:`
Scope the optional fallback configuration to this step.

**86**  `SSH_KEY: ${{ secrets.WEEKBOOK_DEPLOY_KEY }}`
Reload the SSH key only for a possible fallback rollback.

**87**  `SSH_HOST: ${{ vars.SSH_HOST }}`
Reload the same pinned destination.

**88**  `SSH_KNOWN_HOSTS: ${{ secrets.WEEKBOOK_KNOWN_HOSTS }}`
Require the same trusted host identity for rollback.

**89**  `run: |`
Start a conditional shell block.

**90**  `if ! bash ops/probe.sh https://weekbook.duckdns.org; then`
Probe the public domain from outside AWS. The exclamation mark enters recovery on probe failure.

**91**  `bash ops/remote.sh rollback`
Request rollback only for this SHA. The host refuses a stale rollback.

**92**  `exit 1`
Mark the release failed even if the prior images recovered successfully.

**93**  `fi`
End the conditional. A successful external probe finishes the job.
