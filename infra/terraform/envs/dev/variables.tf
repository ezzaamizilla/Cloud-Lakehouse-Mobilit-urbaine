variable "aws_region" {
  description = "Région AWS."
  type        = string
  default     = "eu-west-3"
}

variable "athena_bytes_cutoff" {
  description = "Garde-fou Athena par requête (octets). 10 Gio par défaut."
  type        = number
  default     = 10737418240
}
