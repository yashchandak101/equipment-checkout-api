# Where it can run

| | For | Costs about |
| --- | --- | --- |
| Docker Compose on your computer | Trying it out, and working on it | Nothing |
| Kubernetes on AWS | Many companies, and work that can't wait | From 250 dollars a month, and about 350 with the map |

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
