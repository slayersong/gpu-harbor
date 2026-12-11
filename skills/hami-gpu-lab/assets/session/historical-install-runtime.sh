#!/bin/bash
set -e
sudo -n apt-get update
sudo -n apt-get install -y nvidia-container-toolkit
sudo -n cp -a /etc/docker/daemon.json /home/horde/k8s-setup/hami/docker-daemon.before-hami.json
sudo -n nvidia-ctk runtime configure --runtime=docker
minikube stop -p minikube
sudo -n systemctl restart docker
