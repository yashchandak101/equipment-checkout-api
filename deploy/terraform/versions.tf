terraform {
  required_version = ">= 1.11"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.7"
    }
  }

  # What exists is written down in a bucket, and only one person can change it at a time:
  #   terraform init -backend-config bucket=... -backend-config key=kitroom -backend-config region=...
  backend "s3" {
    encrypt      = true
    use_lockfile = true
  }
}

provider "aws" {
  region = var.region
  default_tags {
    tags = local.tags
  }
}

# Route 53 writes down what its checks saw here, and nowhere else.
provider "aws" {
  alias  = "virginia"
  region = "us-east-1"
  default_tags {
    tags = local.tags
  }
}

locals {
  tags = { project = var.name, managed-by = "terraform" }
}
