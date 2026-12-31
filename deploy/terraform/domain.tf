resource "aws_route53_zone" "this" {
  name = var.domain
}

# One certificate for the web app, and for api., live. and trackers. in front of it. AWS renews it
# by itself, as long as these records are there.
resource "aws_acm_certificate" "this" {
  domain_name               = var.domain
  subject_alternative_names = ["*.${var.domain}"]
  validation_method         = "DNS"
  lifecycle {
    create_before_destroy = true
  }
}

# Both names want the same record as a proof, so there's only one to write.
locals {
  proof = one([
    for option in aws_acm_certificate.this.domain_validation_options : option
    if option.domain_name == var.domain
  ])
}

resource "aws_route53_record" "proof" {
  zone_id = aws_route53_zone.this.zone_id
  name    = local.proof.resource_record_name
  type    = local.proof.resource_record_type
  records = [local.proof.resource_record_value]
  ttl     = 300
}

resource "aws_acm_certificate_validation" "this" {
  certificate_arn         = aws_acm_certificate.this.arn
  validation_record_fqdns = [aws_route53_record.proof.fqdn]
}
