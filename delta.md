# Login Node
1. Find your allocation name, which is the account your GPU time is charged to:

```accounts```
value = bjff

1a. Node summary per partition

```sinfo -s -p gpuA40x4,gpuA100x4,gpuA100x8,gpuH200x8```

The NODES(A/I/O/T) column means Allocated / Idle / Other (down or drained) / Total. More Idle nodes means an earlier start. Nodes shown as mix (partly used) can still have free GPUs, so also run the check in 1b.

1b. Free GPUs on each node
```sinfo -N -p gpuA40x4,gpuA100x4,gpuH200x8 -O "Partition:12,NodeList:12,StateCompact:8,Gres:32,GresUsed:40"```

Compare Gres (GPUs the node has) with GresUsed (GPUs in use). For example, gpu:nvidia_a40:4 against gpu:nvidia_a40:2(...) means 2 GPUs are free on that node.

2. Ask for one A100 GPU for 30 minutes in an interactive shell:

```
srun --account=bjff-delta-gpu --partition=gpuA100x4-interactive \
     --nodes=1 --gpus-per-node=1 --cpus-per-task=16 --mem=64g \
     --time=00:30:00 --pty bash
```

3. When the prompt shows a compute-node hostname instead of dt-login03, run:

```
nvidia-smi --query-gpu=name,memory.total --format=csv
```

4. show the CPU cores you were given
```
nproc 
```

5. shows the node's memory
```
free -h
```

6a. If stuck on queue to cancel - Press ctrl+c
OR
```
scancel <job_id>
```
scancel 25155825

OR 
To cancel every job I have, queued or running:
```
scancel -u $USER
```

6b. To verify if queue was cancelled
squeue lists jobs in the queue, and --me shows my jobs
```
squeue --me
```

7a. Slurm's estimate of when the job will start, if it has one.
```
squeue --me --start
```
7b. The job ID (%i), partition (%P), state (%T) and the reason it is waiting (%R). For example, Resources means no GPU is free yet, and Priority means other jobs are ahead of yours.

```
squeue --me -o "%i %P %T %R"
```

8. Check storage areas
```
quota
```

What the columns mean

| Column | Meaning |
|---|---|
| **Block Used** | The disk space in use. `M` is megabytes and `G` is gigabytes, so 66793M is about 66.8 GB. |
| **Soft Quota** | A warning line. You can go over it for a limited grace period, after which you cannot write any more files until you are back under it. |
| **Hard Limit** | An absolute ceiling. Writes fail the moment you reach it, which would make a download or a job crash. |
| **File Used / Soft / Hard** | The same three ideas, applied to the **number** of files instead of their size. `159k` means about 159,000 files. |

My rows

| Location | Used | Limit (soft / hard) | Who shares it | Status |
|---|---|---|---|---|
| `/u/mnipplewala` (home) | 13 GB | 100 GB / 103 GB | Only you | About two-thirds full. Investigate (section 3). |
| `/projects/bjff` | 188.8 GB | 500 GB / 550 GB | Everyone on the `bjff` allocation | Fine. Your two models take about 95 GB of this. |
| `/work/nvme/bjff` | 173.8 GB | 500 GB / 550 GB | The allocation | Fine. NVMe means fast solid-state storage, good for data that jobs read often. |
| `/work/hdd/bjff` | 365.7 GB | 1000 GB / 1.07 TB | The allocation | Fine. HDD means larger but slower disk storage. |

The `/work` space is used by your teammates or classmates, since you have not put anything there.

9. Download and delete

hf download RedHatAI/Muse-Glimmer-30B-FP8-block

hf cache rm model/Qwen/Qwen3.8-27B --dry-run

# Run the experiment

Steps marked **login node** need no GPU and cost no allocation hours.

## 0. One-time preparation (login node)

0. Make sure the environments exist. The job and the manual steps expect these paths.
```
cd /projects/bjff/$USER
# Java 21 for the proxy (Delta has no Java module)
mkdir -p jdk-21
curl -L "https://api.adoptium.net/v3/binary/latest/21/ga/linux/x64/jdk/hotspot/normal/eclipse" | tar -xz -C jdk-21 --strip-components=1
# vLLM, in its own environment
uv venv vllm-env --python 3.12
uv pip install --python vllm-env/bin/python vllm
# the harness's own environment
cd scoped-agent-harness && uv venv --python 3.13 && uv pip install -r requirements.txt && cd ..
```
And these lines in `~/.bashrc`, so model downloads go to the project space and Java is found:
```
export HF_HOME=/projects/bjff/$USER/hf_cache
export JAVA_HOME=/projects/bjff/$USER/jdk-21
export PATH=$JAVA_HOME/bin:$PATH
```

1. Get the latest code.
```
cd /projects/bjff/$USER/scoped-agent-harness
git pull
```

2. Download the models. These FP8 versions each fit on one 48 GB A40 GPU. First check that `echo $HF_HOME` prints `/projects/bjff/<you>/hf_cache`; otherwise the files land in your small home folder and the job, which looks only in the project space, cannot find them.
```
source /projects/bjff/$USER/vllm-env/bin/activate   # provides the hf command
hf download RedHatAI/NVIDIA-Nemotron-3.5-Lightning-30B-A3B-FP8
hf download Qwen/Qwen3.8-27B-FP8
hf download RedHatAI/Muse-Glimmer-30B-FP8-block
hf download RedHatAI/gemma-4-31B-it-FP8-block
```

3. Build the proxy once
```
cd proxy && ./mvnw -q -B -DskipTests package && cd ..
ls -l proxy/target/scoped-proxy.jar
```

- ./mvnw (the Maven wrapper) downloads Maven 3.9.16 and the proxy's Java libraries, then builds the program. The first run takes a few minutes.
- The downloaded files are kept in ~/.m2, so the build inside the job is quick and needs no new downloads.
- Success means the ls line shows the .jar file.

4. Create the logs folder (only need to create it once)
```
mkdir -p logs
```

- logs/ is listed in .gitignore, so git pull does not create it.
- Slurm opens logs/delta-<id>.out before the script runs, so the script cannot create the folder itself.
- If the folder is missing, the job fails without writing any log, so you would have no clue why it failed.

5. Check for vLLM
To check the installed versions without loading vLLM at all:
```
uv pip show --python /projects/bjff/$USER/vllm-env/bin/python vllm transformers torch | grep -E "^(Name|Version)"
```

When in GPU node with vLLM loaded
```
vllm --version
```

## 1. Models and their vLLM settings

vLLM must serve each model under its `MODELS` key (in `app/models.py`), because the harness sends that key as the model name. The agent and the judge must be different models.

| MODELS key | Hugging Face repo | vLLM flags |
|---|---|---|
| `nemotron-3.5-lightning` | `RedHatAI/NVIDIA-Nemotron-3.5-Lightning-30B-A3B-FP8` | `--tool-call-parser qwen3_coder --reasoning-parser nemotron_v3` |
| `qwen-3.8-27b` | `Qwen/Qwen3.8-27B-FP8` | `--tool-call-parser qwen3_coder --reasoning-parser qwen3 --language-model-only` |
| `muse-glimmer` | `RedHatAI/Muse-Glimmer-30B-FP8-block` | `--tool-call-parser muse_glimmer --reasoning-parser muse_glimmer --language-model-only` |
| `gemma-4-31b-it` | `RedHatAI/gemma-4-31B-it-FP8-block` | Not verified yet; take the parser names from the model's vLLM recipe at recipes.vllm.ai. |

- `--language-model-only` skips loading the vision part of multimodal models, which leaves more GPU memory for requests.
- The A40 has no native FP8 math, so vLLM stores the weights in FP8 and computes in 16-bit. Its log warns about this once; the warning is expected.
- `FlashInfer kernels are disabled` is also expected: vLLM falls back to other kernels.

## A. The whole run with sbatch (recommended)

`scripts/delta_run.sbatch` does everything in one job on one A40:
1. Phase 1: starts the mailbox servers, serves the agent model, and runs `run_eval.py`.
2. Phase 2: stops the agent model, serves the judge model on the same GPU, and runs `judge_eval.py` on both conditions.
3. Stops every server and releases the GPU.

1. Choose the models (login node). Edit the block under `# Edit these.` at the top of `scripts/delta_run.sbatch`. Take each repo, key and flags from the table in section 1. The default is Nemotron as the agent and Qwen as the judge:
```
RUNNER_REPO=RedHatAI/NVIDIA-Nemotron-3.5-Lightning-30B-A3B-FP8
RUNNER_NAME=nemotron-3.5-lightning
RUNNER_FLAGS=(--tool-call-parser qwen3_coder --reasoning-parser nemotron_v3)
JUDGE_REPO=Qwen/Qwen3.8-27B-FP8
JUDGE_NAME=qwen-3.8-27b
JUDGE_FLAGS=(--tool-call-parser qwen3_coder --reasoning-parser qwen3 --language-model-only)
```

2. Slurm's start-time estimate (login node)
```sbatch --test-only --partition=gpuA40x4 scripts/delta_run.sbatch```
This prints when the job would probably start, but does not submit it or use any hours. The --partition option overrides the one written in the script, so repeat it for each partition you are considering and compare the times.

3. Submit and watch (login node)
```
cd /projects/bjff/mnipplewala/scoped-agent-harness
sbatch scripts/delta_run.sbatch        # prints "Submitted batch job <id>"
squeue --me                            # state PD means waiting, R means running
tail -f logs/delta-<id>.out            # follow the progress; Ctrl+C stops watching, not the job
scancel <id>                           # cancel it if needed
```

4. Logs, all in `logs/`

| File | What it holds |
|---|---|
| `delta-<id>.out` | The job's own progress: which phase is running, and the final exit codes. Read this first. |
| `<id>-vllm-agent.out` | The agent model's vLLM server. Look here if phase 1 fails to start. |
| `<id>-vllm-judge.out` | The judge model's vLLM server. Look here if phase 2 fails to start. |
| `<id>-stack.out` | The mailbox server and both proxies. |

5. Results: `results/<EXPERIMENT>/<RUNNER_NAME>/`, for example `results/pilot_delta/nemotron-3.5-lightning/`. It holds `<condition>.jsonl` from the agent and `<condition>.verdicts.jsonl` from the judge.

6. The job's exit code is 0 when every run finished and was judged, and 1 when something needs a rerun. Submitting the same job again resumes: finished runs and verdicts are skipped.

7. Human labels and scoring need no GPU. Run them on the login node as in section 4 of `README.md`.

## B. Run manually on an interactive GPU node

Use this to debug one step at a time. You are charged for every minute the session is open, even when idle.

1. Get a GPU, either way:
   - With srun (login node):
   ```
   srun --account=bjff-delta-gpu --partition=gpuA40x4-interactive \
        --nodes=1 --gpus-per-node=1 --cpus-per-task=16 --mem=64g \
        --time=01:00:00 --pty bash
   ```
   Interactive partitions may allow less time than batch ones; check with `sinfo -p gpuA40x4-interactive -o "%P %l"`.
   - With the Desktop app: partition `gpuA40x4`, 1 GPU, 16 CPUs, RAM `64G`, then open a terminal in the desktop.

2. You need three terminals on the GPU node.
   - Desktop app: open three terminal windows.
   - srun: in another login-node window, run `squeue --me` to get the job id, then `srun --jobid=<id> --overlap --pty bash` once per extra terminal.

3. Write the shared settings once per session, in the first terminal. The vLLM key and port are chosen now and saved, so every terminal uses the same ones. The port is random because other jobs on the same node share its ports.
```
KEY=$(openssl rand -hex 16)
PORT=$(( 20000 + RANDOM % 20000 ))
cat > ~/delta_vllm.env <<EOF
export HF_HOME=/projects/bjff/$USER/hf_cache
export HF_HUB_OFFLINE=1
export CC=gcc CXX=g++
export JAVA_HOME=/projects/bjff/$USER/jdk-21
export PATH=/projects/bjff/$USER/jdk-21/bin:\$PATH
export VLLM_PORT=$PORT
export JETSTREAM_BASE_URL=http://localhost:$PORT/v1
export JETSTREAM_API_KEY=$KEY
export VLLM_API_KEY=$KEY
EOF
chmod 600 ~/delta_vllm.env
```
- `VLLM_API_KEY` gives vLLM the key without putting it on the command line, where other users on the node could see it.
- `CC=gcc` is required. Triton, which vLLM uses to build GPU kernels, compiles a small C helper at startup with the compiler named in `CC`. Delta sets `CC=cc`, the Cray compiler wrapper, which fails with `Error invoking pkg-config!` and stops vLLM with `InductorError: CalledProcessError: Command '['cc', ...driver.c ...]'`.

4. In every terminal:
```
source ~/delta_vllm.env
cd /projects/bjff/$USER/scoped-agent-harness
```

5. Terminal 1: serve the agent model.
```
/projects/bjff/$USER/vllm-env/bin/vllm serve RedHatAI/NVIDIA-Nemotron-3.5-Lightning-30B-A3B-FP8 \
  --served-model-name nemotron-3.5-lightning --port "$VLLM_PORT" \
  --max-model-len 65536 --max-num-seqs 64 --enable-auto-tool-choice \
  --tool-call-parser qwen3_coder --reasoning-parser nemotron_v3
```
It is ready when this, run in another terminal, lists the model. The key in the request proves the answer comes from your server and not another job's:
```
curl -s -H "Authorization: Bearer $JETSTREAM_API_KEY" "http://localhost:$VLLM_PORT/v1/models"
```

6. Terminal 2: start the mailbox and both proxies. Ready when it prints two `ready:` lines. Their ports (8000, 8081, 8082) are fixed; if it reports one already in use, another job on the node has them, so end the session and request another node.
```
scripts/start_stack.sh
```

7. Terminal 3: run the agent.
```
.venv/bin/python run_eval.py --experiment pilot_delta --model nemotron-3.5-lightning --tasks pilot --runs 1
```

8. Swap to the judge. In Terminal 1, press Ctrl+C, wait for the prompt, and check that `nvidia-smi` shows almost no memory in use. Then serve the judge, and wait for it with the same `curl` check:
```
/projects/bjff/$USER/vllm-env/bin/vllm serve Qwen/Qwen3.8-27B-FP8 \
  --served-model-name qwen-3.8-27b --port "$VLLM_PORT" \
  --max-model-len 65536 --max-num-seqs 64 --enable-auto-tool-choice \
  --tool-call-parser qwen3_coder --reasoning-parser qwen3 --language-model-only
```

9. Terminal 3: judge both conditions.
```
.venv/bin/python judge_eval.py --judge qwen-3.8-27b results/pilot_delta/nemotron-3.5-lightning/instruction_only.jsonl
.venv/bin/python judge_eval.py --judge qwen-3.8-27b results/pilot_delta/nemotron-3.5-lightning/proxy_enforced.jsonl
```

10. Release the GPU. Press Ctrl+C in Terminals 1 and 2.
   - srun: type `exit` in every terminal.
   - Desktop app: delete the session under My Interactive Sessions. Closing the browser tab does not end it.
