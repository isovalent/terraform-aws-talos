module "cilium" {
  source = "git::https://github.com/isovalent/terraform-k8s-cilium.git?ref=d20a61ef7d9f4683ee9250ece0a644152bfdbedb"

  depends_on = [
    module.talos
  ]

  cilium_helm_release_name                = "cilium"
  wait_for_total_control_plane_nodes      = true
  total_control_plane_nodes               = var.controlplane_count
  cilium_helm_values_file_path            = var.cilium_helm_values_file_path
  cilium_helm_version                     = var.cilium_helm_version
  cilium_helm_chart                       = var.cilium_helm_chart
  path_to_kubeconfig_file                 = module.talos.path_to_kubeconfig_file
  cilium_helm_values_override_file_path   = var.cilium_helm_values_override_file_path
  pre_cilium_install_script               = file("${path.module}/scripts/pre-cilium-install-script.sh")
  post_cilium_install_script              = file("${path.module}/scripts/post-cilium-install-script.sh")
  extra_provisioner_environment_variables = local.extra_provisioner_environment_variables
}