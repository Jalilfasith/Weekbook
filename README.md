> **Current intern/mentor version:** See [UPGRADE.md](UPGRADE.md) for separate intern Weekbooks, anonymous mentor access, user-ID/password setup, migration, verification, and deployment/rollback instructions. There is no administrator panel or public signup. The historical walkthrough below describes the original single-person tracker; its unauthenticated write examples and old admin instructions no longer apply. CI remains validation-only.

# Weekbook · A Docker learning journal

Build a weekly record of what you studied and what you actually did. Start on Ubuntu with two containers. Finish by releasing those same tested images through Google Artifact Registry and deploying them with a button in GitHub Actions.

## 1 · Meet the two apps

| Part | Where to find it | What it does |
|---|---|---|
| Dashboard | web/index.html, style.css, app.js | HTML lays out the journal. CSS styles it. JavaScript loads weeks, handles search and sends edits to the API. |
| Web server | web/nginx.conf, web/Dockerfile | Nginx serves the dashboard from /usr/share/nginx/html and forwards /api/ requests. |
| Journal API | api/app.py, api/Dockerfile | Gunicorn runs Python code that validates each update and reads or writes SQLite. |
| Storage | Volume journal mounted at /data | The database file /data/weeks.sqlite3 survives container replacement on the same Docker host. |
| Wiring | compose.yaml | Defines both services, their images, port mapping, health checks and storage. |
| Automation | .github/workflows/ci.yml and cd.yml | Checks changes, publishes both images, and deploys a chosen release. |

**Follow one click.** When you click Save update for Week 4, your browser sends JSON to PUT /api/weeks/4 on port 8181. Docker forwards it to Nginx on port 8080. Nginx resolves the Compose service name api and forwards the request to port 8000. Python validates the text and commits it to SQLite. The browser then requests GET /api/weeks and redraws your journal. Only the web port is published.

**Where things live.** GitHub holds your source. Artifact Registry holds two runnable images per release. Your Ubuntu deployment machine holds your journal. GitHub Actions artifacts hold a troubleshooting log and a temporary archive that carries the tested images between jobs. Your journal entries never become part of an image.

## 2 · Run the first version locally

Use Ubuntu with Docker Engine and the Compose v2 plugin. Download Weekbook.zip to Downloads. Run each command in its own terminal line. The explanation follows the command.

```bash
cd ~/Downloads
```
Move into the folder with the ZIP. Adjust the path if your browser saved it elsewhere.

```bash
unzip Weekbook.zip
```
Extract the weekbook folder, including its hidden .github directory. If unzip is missing, Ubuntu's Archive Manager can extract it.

```bash
cd weekbook
```
Enter the project root. Run the remaining local commands here so Compose can find compose.yaml.

```bash
docker version
```
Check that Docker can reach its server. Look for both Client and Server sections.

```bash
docker compose version
```
Check that the Compose plugin is installed. Use a recent v2 release with the --wait option.

```bash
docker compose config --quiet
```
Validate YAML and resolve variables. Silence with exit code zero means the configuration parsed successfully.

```bash
docker compose up -d --build --wait
```
Compose builds each service from its own Dockerfile, creates the shared network and named volume, and starts the API. Once the API health check passes it starts Nginx. The -d option leaves both running in the background. --wait waits for their health checks.

```bash
docker compose ps
```
Expect api and web to show healthy. The web row should show 127.0.0.1:8181 mapped to 8080.

```bash
curl -i http://localhost:8181/api/health
```
Send a request through the same proxy your browser uses. -i shows the HTTP status and headers. Expect HTTP 200 and {"status": "healthy"}.

Open **http://localhost:8181**. Three clearly marked sample weeks introduce Linux, Compose and EC2. Choose **＋ Add week**, enter **4**, title it **My first release**, enter **GitHub Actions** and **Image tags** on separate topic lines, and enter **Built two images** under practicals. Save, search for “release”, then choose **Edit update** and add **Checked the health endpoint**. Totals count entries across all weeks, including the samples. You can edit the samples into your own records.

## 3 · Prove where the data goes

```bash
curl -sS http://localhost:8181/api/weeks | python3 -m json.tool
```
curl fetches the records quietly while still showing errors. The pipe passes the response to Python's JSON formatter. Look for your Week 4 entry.

```bash
docker compose exec api ls -lh /data
```
Run ls inside the API container. -l shows file details and -h makes sizes readable. Find weeks.sqlite3.

```bash
docker compose down
```
Remove the two containers and their network. The named journal volume stays on this host. Adding -v would delete it.

```bash
docker compose up -d --wait
```
Create fresh containers using the existing images and volume. Reload the dashboard and check Week 4. Your deployment machine will have its own separate volume.

## 4 · Read the Dockerfiles like recipes

The API starts FROM a Python slim image. WORKDIR selects /app. RUN installs Gunicorn, creates /data, and gives numeric user 10001 ownership for database writes. COPY puts app.py into /app. USER runs the service as that user. EXPOSE describes port 8000. CMD initializes the database, then exec starts Gunicorn and sends access logs to the container output.

The web app starts FROM Nginx. Its first COPY installs the route configuration. Its second COPY installs the dashboard files. It inherits Nginx's startup command. In the proxy configuration, Docker's embedded DNS resolves api to its current container address. The forwarded URI keeps the full /api/ path.

In compose.yaml, build selects a directory containing a Dockerfile. image names the build result. The local defaults are weekbook/api:local and weekbook/web:local. CD supplies REGISTRY and TAG to select release images. depends_on waits for initial API readiness. The web health check tests the static page, while /api/health also checks that the database can be read.

## 5 · Run three debugging drills locally

**Drill A · The page opens, but records fail to load.**

```bash
docker compose stop api
```
Stop just the backend. Refresh the dashboard. The HTML can still load because Nginx is running.

```bash
curl -i http://localhost:8181/api/health
```
Expect a gateway error, commonly HTTP 502. You reached the web container, and the failure is on its upstream connection.

```bash
docker compose ps -a
```
Include stopped containers. Compare the state of api with web.

```bash
docker compose logs --tail=20 web
```
Read the most recent proxy messages. Look for an upstream connection or name-resolution error.

```bash
docker compose up -d --wait
```
Restore the service. Repeat the health request until it returns 200, then refresh the dashboard. DNS may take several seconds to refresh.

**Drill B · A healthy container on the wrong port.**

```bash
WEB_PORT=8282 docker compose up -d --wait
```
Set WEB_PORT for this command. Compose recreates web with 8282 on the host, keeping 8080 inside the container.

```bash
curl -i http://localhost:8181/
```
The old address usually reports connection refused. If a different application occupies the port you may see that application's content.

```bash
docker compose port web 8080
```
Ask Docker which host address points to the container's port 8080. Expect 127.0.0.1:8282.

```bash
curl -i http://localhost:8282/api/health
```
Verify that the app is healthy at the discovered address.

```bash
docker compose up -d --wait
```
Restore the default 8181 mapping. If that port was already occupied before the lab, keep the 8282 override and use that address throughout local testing.

**Drill C · The API rejects an update.**

```bash
curl -i -X PUT http://localhost:8181/api/weeks/5 -H 'Content-Type: application/json' -d '{"title":"","topics":"CI","labs":""}'
```
-X PUT selects the save operation, -H identifies the body format, and -d supplies the JSON. Expect HTTP 400 with a message about the missing title. This request does not write a record.

```bash
docker compose logs --tail=10 api
```
Find the PUT request and its 400 status. The backend received and rejected the data, so changing Docker ports would not fix this failure.

```bash
curl -i -X PUT http://localhost:8181/api/weeks/5 -H 'Content-Type: application/json' -d '{"title":"Debugging lab","topics":"HTTP 400","labs":"Fixed an invalid update"}'
```
Supply a valid title. This creates or updates Week 5. Choose a spare week if you already use it. Expect HTTP 200. Refresh the dashboard.

## 6 · Prepare Google Artifact Registry

For the cloud section use a **private GitHub repository**, a billing-enabled Google Cloud lab project you administer and a dedicated Ubuntu x64 deployment host. Artifact storage and a cloud VM can incur charges. The local exercises work independently. The dashboard is a single-user lab with loopback-only access.

In GitHub create an empty private repository named weekbook, without a starter README. In its Settings → Actions → General, allow the GitHub and Google actions used in this project. Open **Google Cloud Shell** for the commands in sections 6 and 7. Replace the two example values below. Use the Google Cloud **project ID**, and use the numeric GitHub repository ID from the authenticated CLI lookup in section 7.

```bash
export PROJECT_ID='your-google-project-id'
export REGION='asia-south1'
export REPO='weekbook'
```
These three shell variables name your project, chosen registry region and Docker repository. Keep this Cloud Shell session open.

```bash
gcloud config set project "$PROJECT_ID"
```
Select the project for the following gcloud commands.

```bash
gcloud services enable artifactregistry.googleapis.com iam.googleapis.com iamcredentials.googleapis.com sts.googleapis.com cloudresourcemanager.googleapis.com
```
Enable image storage, identity management, temporary credentials, token exchange and project lookup. Your administrator may need to run the setup commands.

```bash
gcloud artifacts repositories create "$REPO" --repository-format=docker --location="$REGION" --immutable-tags
```
Create the Docker registry repository. Immutable tags prevent a release tag being redirected to different image contents. Re-running the publish job for an already published commit should use the original release if its tag exists; a fresh commit produces a new tag.

```bash
export REGISTRY="$REGION-docker.pkg.dev/$PROJECT_ID/$REPO"
echo "$REGISTRY"
```
Build and print the destination prefix. GitHub will append /api or /web and the 40-character Git commit SHA.

## 7 · Connect GitHub to Google without a stored cloud key

GitHub issues a short-lived identity token. Google checks its claims against your repository and branch, then permits an approved workflow to impersonate a service account. Use one account to publish and a second to pull.

On a terminal with GitHub CLI installed and signed into your GitHub account, run the following, replacing OWNER. The command asks GitHub for your repository's numeric ID and prints just that field.

```bash
gh api repos/OWNER/weekbook --jq .id
```

Back in the same **Cloud Shell**, paste that number in place of 123456789. Replace OWNER with the exact GitHub user or organization.

```bash
export GH_ID='123456789'
export GH_REPO='OWNER/weekbook'
export NUMBER="$(gcloud projects describe "$PROJECT_ID" --format='value(projectNumber)')"
```
GH_ID anchors trust to the unique repo. GH_REPO identifies the workflow path. NUMBER captures Google's numeric project identifier for identity resource names.

```bash
gcloud iam service-accounts create weekbook-publish
gcloud iam service-accounts create weekbook-deploy
```
The first command creates the publisher identity. The second creates the deployment reader.

```bash
export PUBLISH_SA="weekbook-publish@$PROJECT_ID.iam.gserviceaccount.com"
export DEPLOY_SA="weekbook-deploy@$PROJECT_ID.iam.gserviceaccount.com"
```
Each command stores the corresponding service account email for the next steps.

```bash
gcloud artifacts repositories add-iam-policy-binding "$REPO" --location="$REGION" --member="serviceAccount:$PUBLISH_SA" --role=roles/artifactregistry.writer
gcloud artifacts repositories add-iam-policy-binding "$REPO" --location="$REGION" --member="serviceAccount:$DEPLOY_SA" --role=roles/artifactregistry.reader
```
Grant the publisher permission to upload and the deployment account permission to download. Both bindings apply only to this repository.

```bash
gcloud iam workload-identity-pools create weekbook --location=global --display-name="Weekbook Actions"
```
Create a pool to hold the external identities Google accepts.

```bash
gcloud iam workload-identity-pools providers create-oidc github --location=global --workload-identity-pool=weekbook --display-name="GitHub" --issuer-uri="https://token.actions.githubusercontent.com" --attribute-mapping="google.subject=assertion.sub,attribute.workflow=assertion.workflow_ref" --attribute-condition="assertion.repository_id=='$GH_ID' && assertion.ref=='refs/heads/main'"
```
Register GitHub as the issuer. The condition limits authentication to this repository on main. Map the workflow reference so each service account can trust a specific workflow file.

```bash
export POOL="projects/$NUMBER/locations/global/workloadIdentityPools/weekbook"
export WIF_PROVIDER="$POOL/providers/github"
export PRINCIPAL="principalSet://iam.googleapis.com/$POOL/attribute.workflow/$GH_REPO/.github/workflows"
```
Build the complete pool, provider and workflow identity paths.

```bash
gcloud iam service-accounts add-iam-policy-binding "$PUBLISH_SA" --role=roles/iam.workloadIdentityUser --member="$PRINCIPAL/ci.yml@refs/heads/main"
gcloud iam service-accounts add-iam-policy-binding "$DEPLOY_SA" --role=roles/iam.workloadIdentityUser --member="$PRINCIPAL/cd.yml@refs/heads/main"
```
Allow the main-branch CI workflow to impersonate the publisher, and the CD workflow to impersonate the reader. Keep the workflow filenames unchanged.

```bash
printf 'REGISTRY=%s\nWIF_PROVIDER=%s\nPUBLISH_SA=%s\nDEPLOY_SA=%s\n' "$REGISTRY" "$WIF_PROVIDER" "$PUBLISH_SA" "$DEPLOY_SA"
```
Print the four configuration values. In GitHub go to **Settings → Secrets and variables → Actions → Variables → New repository variable**. Add each printed name and value separately. These are resource identifiers. The login token is generated during a job and supplied to Docker through standard input.

## 8 · Push your first release and read the CI run

Back in your **local project root**, configure GitHub authentication first if needed. With GitHub CLI, gh auth login opens the sign-in flow; select GitHub.com and HTTPS. Then gh auth setup-git configures Git to use those credentials.

```bash
git init -b main
```
Create a local Git repository with main as its initial branch.

```bash
git add .
```
Stage the source, Compose file and hidden workflows. The .gitignore excludes generated credentials, databases and Python cache files.

```bash
git commit -m "Build Weekbook learning journal"
```
Save a first revision with a descriptive message. If Git asks for your identity, configure your normal Git username and email, then retry.

```bash
git remote add origin https://github.com/OWNER/weekbook.git
```
Replace OWNER. Give your private GitHub repository the local name origin.

```bash
git push -u origin main
```
Upload main and remember its remote tracking branch. This push triggers Check and publish.

Open **GitHub → Actions → Check and publish → latest run**. Expand the steps inside each job.

| Workflow operation | What happens | What to check |
|---|---|---|
| on / runs-on | A pull request or push to main starts a fresh Ubuntu runner for check. YAML indentation groups steps under a job. | Event and branch at the top of the run. |
| checkout / unittest discover | checkout copies the revision. Python finds test_app.py under api and runs tests against a temporary database. | Both tests pass. |
| compose up / curl | Compose builds both images. curl requests the page, writes a test week and reads it back. Python checks the returned JSON. | Both containers healthy and all three HTTP calls succeed. |
| logs / upload-artifact | Compose collects stdout and stderr into compose.log; always() also runs this step after a failed check. | Download compose-logs from the run summary. |
| docker save / gzip | On a main push, save both tested images to a compressed archive. | tested-images artifact, kept one day. |
| needs / download / load | A separate publish job starts after check succeeds. It downloads the archive and imports the exact tested image layers. | A pull request skips this job. |
| auth / docker login | The publish job requests a GitHub identity token. Google exchanges it for temporary credentials. Docker reads the access token through stdin. | id-token: write exists only on jobs needing cloud access. |
| docker tag / docker push | A loop runs for api and web. tag gives each tested image its full registry address and release SHA; push uploads it. | Artifact Registry → weekbook lists api and web with the same tag. |

```bash
git rev-parse HEAD
```
Print the full commit SHA of your local checkout. After the main publish job succeeds, copy the SHA from that published revision for deployment.

**Try a pull-request failure.** On your laptop, run the following commands individually.

```bash
git switch -c practice/failing-check
```
Create and enter a training branch. In api/test_app.py, change the expected health code in test_health_and_validation from 200 to 201. Leave the API unchanged.

```bash
git add api/test_app.py
git commit -m "Practice reading a failed health check"
git push -u origin practice/failing-check
```
The first command stages only the test. The second records the change. The third uploads the branch. In GitHub click **Compare & pull request**, select main as the base and open the PR. Open **Checks → Test the API**. Find the assertion comparing the actual 200 with the expected 201. Publishing should be skipped.

Edit the expectation back to 200. In the same branch run:

```bash
python3 -m unittest discover -s api -v
git add api/test_app.py
git commit -m "Restore expected health status"
git push
```
The first command verifies the fix locally. The next two stage and commit it. The last updates the open PR and triggers another check. Once green, close this practice PR, or merge it if you want another published revision. In repository settings you can require the **check** status before merging where your plan supports branch rules.

## 9 · Prepare the CD destination

Use a dedicated private Ubuntu x64 lab VM with Docker Engine, the Compose plugin, Git and curl available. This can be an EC2 instance like the one from your Nginx lab. The runner contacts GitHub outbound. Port 8181 stays bound to localhost. Use trusted collaborators only; a runner account with Docker access has administrative power on that machine.

1. On the VM, sign in as the ordinary lab user who will run the service. Run **docker info** to verify this account can access the Docker daemon, **docker compose version** to verify Compose, and **curl --version** to confirm curl. If Docker is missing, use the linked Ubuntu installation guide below.
2. In your private repository, open **Settings → Actions → Runners → New self-hosted runner**. Select **Linux / x64**. In the VM terminal run the download and configuration commands GitHub displays. They contain a current runner version, checksum and short-lived registration token specific to your repo.
3. The displayed **mkdir** creates the runner directory and **cd** enters it. **curl** downloads the runner. The checksum command verifies the download. **tar** extracts it. **./config.sh** registers the VM with your private repository. At the prompt for additional labels enter **weekbook**. Keep the default runner group and work directory. Stay in the runner directory.
4. Use the following service commands so CD can run after you disconnect.

```bash
sudo ./svc.sh install "$(whoami)"
```
Install the runner as a system service under the current lab user. whoami supplies that user's name. Run this after registration.

```bash
sudo ./svc.sh start
```
Start the service. GitHub's Runners page should show **Idle** with labels self-hosted, linux, x64 and weekbook. If the service cannot access Docker after a group change, restart the runner service.

5. In GitHub **Settings → Environments**, create **lab** if your plan supports environments for private repositories. Restrict deployment branches to **main** and add required reviewers if available. An approval then pauses deployment before the runner executes the job. If environment protection is unavailable, the manual workflow trigger still gives you a release decision. If your plan rejects environments for your private repo, remove the single **environment: lab** line in cd.yml and commit it through a reviewed change before using CD.

## 10 · Deploy, verify and roll back

1. Confirm **Check and publish → publish** succeeded for your chosen main commit. Verify both image tags in the registry. In GitHub choose **Actions → Deploy journal → Run workflow**. Select branch **main**, paste the full published SHA into **tag** and click **Run workflow**. Approve the lab deployment if prompted.
2. Read the CD steps. The Bash pattern checks for 40 lowercase hexadecimal characters. checkout downloads main and its history. **git merge-base --is-ancestor** verifies the selected commit belongs to main's history. **git checkout --detach** selects the matching compose.yaml. Google authenticates the read-only deploy account. **mktemp -d** makes a temporary Docker login directory. The shell **trap** removes that directory when the step ends.
3. **docker compose pull** downloads both selected images. **docker compose up -d --no-build --wait** starts the release on the VM and reuses its journal volume. The final curl requests test the database route and dashboard. A green job means both checks passed. Re-running the same release reuses the same volume and image versions.
4. On the VM use this command to see what is running.

```bash
docker ps --format 'table {{.Names}}\t{{.Image}}\t{{.Status}}'
```
List the active containers, full image names and status. Both Weekbook image names should end in your chosen SHA.

5. On your **laptop**, replace the VM username and host below. If your VM requires an explicit key add -i followed by the path to your usual key. Keep this terminal open.

```bash
ssh -N -L 9191:127.0.0.1:8181 ubuntu@YOUR_VM_HOST
```
SSH opens a tunnel with no remote shell. Laptop port 9191 forwards to port 8181 on the VM. Open **http://localhost:9191** to view the deployed journal. Your local development journal on 8181 remains independent. Add an update on the VM, redeploy the same release and confirm it persists.

6. **Rollback exercise.** Publish a second commit with a visible change to the dashboard heading and deploy it. To restore the first version, run Deploy journal again with the first green release SHA. Verify the old heading and your saved week. This lab keeps one database schema across both releases. A failed health check marks the deployment failed; select a previous working SHA to roll back.

## Troubleshooting lookup

| Symptom | Inspect | Likely fix |
|---|---|---|
| Port already allocated | docker compose ps and ss -ltn | Use a free WEB_PORT for the local lab. On the deployment host reserve 8181 for Weekbook. |
| Week missing after deployment | Compare localhost:8181 and localhost:9191 | Each host has its own journal. Restart the same Compose project on the same host to reuse its volume. |
| CI test fails | Actions → check → first failed step | Run the same unittest or curl command locally. Correct the expectation, route or payload and push the fix to the branch. |
| OIDC authentication denied | Provider condition, numeric GitHub repo ID, workflow_ref binding and Actions branch | Check main and exact repository/workflow spelling. Allow a few minutes after new IAM bindings. |
| Push denied after successful auth | REGISTRY, region, publisher email, repository IAM | Point at the Docker repository you created and confirm writer permission there. |
| Deploy stays queued | Runner status, labels and environment approval | Start the service, add the weekbook label, or approve the waiting environment. |
| Manifest unknown | Registry image names and tags | Use the full SHA for which both pushes completed. A PR-only check produces no release images. |
| Page works on VM but not laptop | SSH session and local port 9191 | Keep the tunnel running and browse the laptop address from step 10. |
| Database unavailable | docker compose logs api and docker compose exec api ls -ldn /data | Verify the named volume mounts at /data and the API user (10001) can write. Preserve the volume while diagnosing. |

## End of a study session

Use **docker compose stop** in the local project to pause the containers, or **docker compose start** to resume them. Ctrl+C in the SSH tunnel terminal closes the tunnel. Your remote app still runs. When finished with a paid lab VM, stop it in the cloud console. VM disks and stored registry images may continue to incur charges. Keep the journal volume or back up the database before retiring a machine.

## Official references

- [Docker Engine and Compose installation on Ubuntu](https://docs.docker.com/engine/install/ubuntu/)
- [Google Artifact Registry image push and pull](https://cloud.google.com/artifact-registry/docs/docker/pushing-and-pulling)
- [Google Workload Identity Federation for deployment pipelines](https://cloud.google.com/iam/docs/workload-identity-federation-with-deployment-pipelines)
- [Google authentication action](https://github.com/google-github-actions/auth)
- [Register a GitHub self-hosted runner](https://docs.github.com/en/actions/how-tos/manage-runners/self-hosted-runners/add-runners)
- [Run the runner as a service](https://docs.github.com/en/actions/how-tos/manage-runners/self-hosted-runners/configure-the-application)
- [Manually trigger a GitHub workflow](https://docs.github.com/en/actions/managing-workflow-runs/manually-running-a-workflow)
