output "connect" {
  description = "Lets kubectl talk to the cluster."
  value       = "aws eks update-kubeconfig --region ${var.region} --name ${aws_eks_cluster.this.name}"
}

output "name_servers" {
  description = "Enter these where you bought the domain. Until then, the certificate has to wait."
  value       = aws_route53_zone.this.name_servers
}

output "values" {
  description = "For deploy/production/values.yaml."
  value = {
    domain = var.domain
    settings = {
      AWS_REGION       = var.region
      POSTGRES_HOST    = aws_db_instance.this.address
      POSTGRES_SSLMODE = "require"
      PHOTOS_BUCKET    = aws_s3_bucket.photos.bucket
      KAFKA_SERVERS    = var.tracking ? aws_msk_cluster.this[0].bootstrap_brokers_tls : ""
      KAFKA_TLS        = "1"
      KAFKA_COPIES     = tostring(local.size.buildings)
      SEARCH_URL       = var.search ? "https://${aws_opensearch_domain.this[0].endpoint}" : ""
    }
    networkPolicy = { ingressNetworks = [local.public_networks] }
  }
}

output "certificate" {
  description = "For deploy/production/cluster.yaml."
  value       = aws_acm_certificate_validation.this.certificate_arn
}

output "administrator" {
  description = "For deploy/production/database.yaml. Not the password, only where it is."
  value       = aws_db_instance.this.master_user_secret[0].secret_arn
}
