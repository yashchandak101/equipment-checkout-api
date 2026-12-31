variable "name" {
  description = "In front of the name of everything."
  type        = string
  default     = "kitroom"
}

variable "region" {
  type    = string
  default = "ap-south-1"
}

variable "domain" {
  description = "Where the web app is, such as kitroom.example.com. You have to own it."
  type        = string
}

variable "size" {
  description = "`small` is for trying it out, and one building can take it down. `large` has two of everything, in different buildings."
  type        = string
  default     = "small"
  validation {
    condition     = contains(["small", "large"], var.size)
    error_message = "It's either small or large."
  }
}

variable "tracking" {
  description = "Whether to follow trackers on a map. That needs Kafka, which is the most expensive part."
  type        = bool
  default     = false
}

variable "search" {
  description = "Whether to have OpenSearch. Without it, PostgreSQL searches."
  type        = bool
  default     = false
}

variable "admins" {
  description = "ARNs of the people and roles that may change the cluster."
  type        = set(string)
}

variable "admin_networks" {
  description = "From where they may do that, such as 203.0.113.7/32 for your office."
  type        = set(string)
  validation {
    condition     = !contains(var.admin_networks, "0.0.0.0/0")
    error_message = "That's the whole internet."
  }
}

variable "alarm_email" {
  description = "Who hears about alarms, and about the bill."
  type        = string
}

variable "budget" {
  description = "Dollars a month. You get an email at 80 percent of it, and when it looks like it won't be enough."
  type        = number
  default     = 300
}

variable "redis_password" {
  description = "Raise this number to get a new password for Redis. The old one works until the pods have the new one."
  type        = number
  default     = 1
}

locals {
  is_large = var.size == "large"
  sizes = {
    small = {
      buildings   = 2
      database    = "db.t4g.small"
      storage     = 20
      backup_days = 7
      cache       = "cache.t4g.micro"
      kafka       = "kafka.t3.small"
      search      = "t3.small.search"
    }
    large = {
      buildings   = 3
      database    = "db.m7g.large"
      storage     = 200
      backup_days = 30
      cache       = "cache.m7g.large"
      kafka       = "kafka.m7g.large"
      search      = "m7g.large.search"
    }
  }
  size = local.sizes[var.size]
}
