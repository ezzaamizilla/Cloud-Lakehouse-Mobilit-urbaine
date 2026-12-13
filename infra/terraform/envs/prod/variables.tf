variable "aws_region" {
  description = "Région AWS."
  type        = string
  default     = "eu-west-3"
}

variable "athena_bytes_cutoff" {
  description = "Garde-fou Athena par requête (octets). 100 Gio par défaut."
  type        = number
  default     = 107374182400
}
