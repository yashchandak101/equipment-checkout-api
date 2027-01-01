# Where it can run

| | For | Costs about |
| --- | --- | --- |
| Docker Compose on your computer | Trying it out, and working on it | Nothing |
| [One server](#one-server) | A small company, or a demo that others can visit | 5 to 15 dollars a month |
| [Kubernetes on AWS](#kubernetes-on-aws) | Many companies, and work that can't wait | From 250 dollars a month, and about 350 with the map |

## One server

Any server with Ubuntu 24.04 and 4 GB of memory will do, or 8 GB with Grafana. It also runs on ARM.
[Ansible](../../deploy/ansible) does the rest: a firewall, updates every night, certificates,
passwords that it makes up, and backups.

[A test](../../.github/workflows/server.yml) does all of this on a real machine: it sets one up,
updates it while people work, installs a broken version, burns everything down, and makes a new one
from the last backup.

### The first time

1. Rent a server, and make sure that you can sign in with a key: `ssh ubuntu@203.0.113.7`. If your
   provider has a firewall of its own, open ports 80 and 443 there.

2. Where you bought your domain, enter two records that lead to it:

   | Type | Name | Value |
   | --- | --- | --- |
   | A | `kitroom.example.com` | `203.0.113.7` |
   | A | `*.kitroom.example.com` | `203.0.113.7` |

3. On your own computer:

   ```sh
   pipx install --include-deps ansible
   cd deploy/ansible
   ansible-galaxy collection install --requirements-file requirements.yml
   cp inventory.example.yml inventory.yml   # Enter your domain and your address.
   ansible-playbook site.yml
   ```

   The first time takes a quarter of an hour, because the server builds everything itself.

4. Copy the password of the backups to a safe place. Without it, nobody can read them:

   ```sh
   ssh ubuntu@203.0.113.7 sudo cat /opt/kitroom/backups.password
   ```

### Every day

`ansible-playbook site.yml` again installs the newest version. It's built and tried before anyone
depends on it, and visitors only notice that a page takes a few seconds longer. If the new version
doesn't work, the old one goes on. To stay on one version, set `kitroom_version` to a commit.

On the server, `sudo kitroom` is Docker Compose with the right files:

```sh
sudo kitroom ps
sudo kitroom logs --follow api
sudo kitroom exec db psql --username postgres kitroom
```

### Someone can't sign in any more

"Forgot your password?" sends a link by email. If someone has lost their phone with the codes, and
the recovery codes too, make sure that it's really them. Then turn off the second step, and they can
set it up again:

```sh
sudo kitroom exec api python manage.py turn_off_second_step meera@example.com
```

### Backups

Every night at 02:30 UTC, [restic](https://restic.net) saves the database, the photos, and the keys.
It keeps two weeks of days, two months of weeks and a year of months. Every Sunday, the last backup
is restored into a second database and compared with the real one.

By default they stay on the server, and burn with it. So give them
[another place](../../deploy/ansible/inventory.example.yml), such as a bucket.

| What happened | What to do |
| --- | --- |
| Someone deleted something important | On the server: `sudo kitroom-restore everything`. That also undoes everything since then |
| The server is gone | Rent a new one, change its address in `inventory.yml` and at your domain, and run `ansible-playbook restore.yml` |

### Who answers questions

By default, a practice model, which only knows a few kinds of sentences. For real answers, give
`inventory.yml` one of these, and run the playbook again:

| | Where your questions go | `kitroom_ai` |
| --- | --- | --- |
| Claude | To Anthropic | `anthropic_key` |
| Another service that speaks OpenAI's language | To that service | `url`, `model` and `key` |
| A model of your own, with [Ollama](https://ollama.com) | Nowhere | `url` and `model`, as below |

```yaml
kitroom_ai:
  url: http://10.0.0.5:11434/v1
  model: qwen3.5:4b
  options: { reasoning_effort: none, temperature: 0, presence_penalty: 0 }
  seconds: 600 # How long an answer may take. Without a graphics card, it needs more.
  # So that manuals are found by what they mean, and not only by their words.
  embeddings_url: http://10.0.0.5:11434/v1
  embeddings_model: embeddinggemma
```

[We measured](../assistant.md#how-often-its-right) how often the small ones are right. Companies
have to switch the assistant on, and each one may use 2 million tokens a month. In the cluster, the
same settings are in [`values.yaml`](../../deploy/helm/kitroom/values.yaml), and the keys go into
the secret.

## Kubernetes on AWS

> **Be warned:** this part has never built anything real, because that costs money every hour. Its
> [tests](../../deploy/terraform/tests/kitroom.tftest.hcl) check what it *would* build, with a
> made-up AWS. The chart is different. [A test](../../.github/workflows/kubernetes.yml) installs it
> in a real cluster, updates it while people work, and lets Argo CD take over.

[Terraform](../../deploy/terraform) builds everything around the programs. It has two sizes:

| | `small` | `large` |
| --- | --- | --- |
| Buildings (availability zones) | 2 | 3 |
| If one goes dark | It may be down until AWS has repaired it | It goes on, after two minutes at most |
| PostgreSQL | One, with 7 days of backups | Two, with 30 days |
| Ways out to the internet | 1 | One per building |

Two switches add what costs most: `tracking` for Kafka, and `search` for OpenSearch. Without them
there's no map, and PostgreSQL searches.

### The first time

1. A bucket where Terraform writes down what exists:

   ```sh
   aws s3 mb s3://YOUR-BUCKET
   cd deploy/terraform
   terraform init -backend-config bucket=YOUR-BUCKET -backend-config key=kitroom -backend-config region=ap-south-1
   ```

2. What you want, in `terraform.tfvars`:

   ```hcl
   domain         = "kitroom.example.com"
   admins         = ["arn:aws:iam::123456789012:role/admin"]
   admin_networks = ["203.0.113.7/32"]
   alarm_email    = "you@example.com"
   ```

3. The domain comes first, because AWS only gives you a certificate for it once it's yours. Enter
   the four `name_servers` where you bought it:

   ```sh
   terraform apply -target aws_route53_zone.this
   terraform output name_servers
   ```

4. Everything else. The cluster and the database take a while:

   ```sh
   terraform apply
   $(terraform output -raw connect)
   ```

5. Two helpers. External Secrets brings the passwords into the cluster, so nobody has to look at
   one. Argo CD installs what's in this repository.

   ```sh
   helm install external-secrets external-secrets --repo https://charts.external-secrets.io \
     --namespace external-secrets --create-namespace --wait
   kubectl create namespace argocd
   kubectl apply --server-side --namespace argocd \
     --filename https://raw.githubusercontent.com/argoproj/argo-cd/stable/manifests/install.yaml
   ```

6. Copy what `terraform output` says into the three files in
   [`deploy/production`](../../deploy/production). Set `image.tag` to the newest commit on `main`,
   and commit all that. None of it is a secret.

7. The way in, the passwords, the role and the database for the programs, and then the programs:

   ```sh
   kubectl apply --filename deploy/production/cluster.yaml
   # The comment in deploy/production/database.yaml has the four commands for the database.
   kubectl apply --namespace argocd --filename deploy/argocd/kitroom.yaml
   ```

8. Emails need a name and a password that Terraform can't make up. Create them in Amazon SES, and
   add them to the secret `kitroom/keys` as `EMAIL_USER` and `EMAIL_PASSWORD`.

### Another version, and back

Change `image.tag` in [`values.yaml`](../../deploy/production/values.yaml) and push. Argo CD first
runs the migrations, and then replaces one pod after another. If the new ones don't start, the old
ones stay.

To go back, revert that commit. Migrations only ever add things, so the version before works with
them too. [A test](../../backend/tests/test_migrations.py) looks after that.

### A new password

- **Redis:** raise `redis_password` in `terraform.tfvars`, and apply. Until the pods have the new
  one, both work.
- **Everything else:** change it in Secrets Manager. The comments in
  [`secrets.tf`](../../deploy/terraform/secrets.tf) say what to look out for.

External Secrets notices within an hour. After that, this gives it to every pod, without a break:

```sh
kubectl rollout restart deployment --namespace kitroom
```
