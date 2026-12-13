# Terraform for running the harness on Amazon ECS (Fargate)

This creates everything one pipeline run needs, in one region:

| Resource | What it is for |
|---|---|
| A VPC with private subnets in `az_count` zones (default 2) | The task runs here. There is no internet gateway and no NAT, so the task can reach only the endpoints below. |
| VPC endpoints: `ecr.api`, `ecr.dkr`, `logs`, `bedrock-runtime` (interface) and `s3` (gateway) | Pulling the image, CloudWatch logs, the Bedrock calls, and the results upload (S3 also serves ECR's image layers). |
| Security groups | The task has no inbound rules and only HTTPS outbound. The endpoints accept HTTPS from the task only. |
| An ECR repository | Holds the image. Untagged images are deleted after 7 days. |
| An S3 bucket (unless `results_bucket` names an existing one) | Each task uploads `results/` to `<prefix>/results-MM-DD-HH-MM/`. |
| IAM roles | Execution role: pulls the image and writes the logs. Task role: may invoke Bedrock models and `s3:PutObject` under the prefix, nothing else. |
| An ECS cluster, a log group, a task definition | X86_64, 2 vCPU and 4 GB, `stopTimeout` 120 seconds. Its environment variables come from the variables below. |

It creates no ECS service: the pipeline exits when it is done, so each run is a one-off task.

## Before you start

- Make sure your account can use both models in `region`: the agent's, and the judge's (default `openai.gpt-oss-120b-1:0`). Invoke each once yourself, from the Bedrock playground or `aws bedrock-runtime converse`. A first use can need a one-time step, such as Anthropic's use-case form or an AWS Marketplace subscription that your own user accepts. The task role is deliberately not allowed to subscribe.
- Use AWS credentials that can create the resources above. Terraform keeps its state in a local `terraform.tfstate`. Add a `backend "s3"` block to `versions.tf` if more than one person runs it.

## Steps

The quickest way is `deploy/run_on_aws.sh` from the repository root. It runs `terraform apply` and then asks yes or no before each further step: build and push the image, start the task, follow its logs until it stops, and download its results into `results-aws/`. Answering no stops it, and running it again repeats only what is needed: `apply` then finds nothing to change. The same steps by hand:

From the repository root, on a machine with Docker, Terraform 1.6 or newer, and the AWS CLI:

```bash
cd deploy/terraform
cp terraform.tfvars.example terraform.tfvars    # set bedrock_model, experiment, tasks, runs
terraform init
terraform apply

# Build and push the image to the new repository (again after every code change).
../../scripts/push_image.sh

# Start a run, then follow it in CloudWatch.
eval "$(terraform output -raw run_task_command)"
aws logs tail "$(terraform output -raw log_group)" --follow

# Fetch the results when the task has stopped.
aws s3 ls "$(terraform output -raw results_s3_uri)/"
aws s3 sync "$(terraform output -raw results_s3_uri)/results-MM-DD-HH-MM/" ../../results/
```

`terraform apply` does not build or push the image. `scripts/push_image.sh [tag]` does: it reads the repository from Terraform's output, logs Docker in to ECR, builds with `scripts/build_image.sh`, and pushes. The task definition runs `:latest` unless `image_tag` says otherwise. A new push of that tag is used by the next task, without another `apply`.

To change the experiment, edit `terraform.tfvars` and run `terraform apply` again. That registers a new revision of the task definition, and the next `run-task` uses it. The task's exit code is the pipeline's. Find it with `aws ecs describe-tasks`, or in the console under the stopped task.

## Cost

Fargate is billed only while a task runs. The interface endpoints cost money for as long as they exist: 4 endpoints in 2 zones are 8 endpoint-hours each hour, about $0.08/hour or $60/month in us-east-1, plus a small charge per GB. The S3 gateway endpoint is free. When you are done for a while, run `terraform destroy`. It keeps a bucket that still holds results: copy them out and empty the bucket first if you want it removed too.

## Using another model server

The VPC has no internet route, so `MODEL_SERVER=remote-api` (Jetstream2, OpenRouter and the rest) or a remote Ollama cannot be reached from it. That would need a NAT gateway and a public subnet, which this does not create.
