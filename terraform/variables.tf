variable "gateway" {
  description = "Address of the home router"
  type        = string
  default     = "192.168.1.1"
}

variable "piholes" {
  description = "Pi-hole VMs, with the node each one runs on and its fixed address."
  type = map(object({
    node    = string,
    address = string
  }))
}