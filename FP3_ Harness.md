# **FP3: Harness** **Group X \- Project Title**

In FP2, you designed an agentic system and proposed a study to investigate a specific research question. In this deliverable, you will implement your agentic system as well as the experimental setup needed to conduct that study. By the end of this milestone, you should be able to run your experimental conditions on a set of tasks, record the relevant data, and compute the measures you proposed in FP2, which will become the next deliverable. Please note that you do not need to run your experiments just yet. FP3 is designed to focus on developing a reproducible research instrument.

**Please remove all prompts from this document and submit a well-formatted PDF document.**

## **Harness Implementation**

Your harness will include your agentic application, filesystem, sandbox, and evaluation suite. Your implementation (and your repo) should include the following:

1. **A functional agentic system.** Implement the core architecture, tools, and task environment described in the Method section of FP2. The system should run end to end on representative tasks. Document any changes to the proposed design.  
2. **Experimental conditions.** Implement the conditions/baselines in your FP2 Procedure. You should be able to select a condition through a configuration or run parameter, without manually rewriting your implementation. Clearly identify the manipulated variable(s) and what is held constant across conditions.  
3. **An experiment runner.** Provide a repeatable way to load tasks from your dataset/benchmark and execute the chosen condition. The runner should identify tasks and trials, support repeated runs when needed, and save results rather than requiring manual collection.  
4. **Logging and measurement.** Save structured run-level records containing the task ID, condition, trial ID, model/configuration, final output, and the information needed to compute your measures (e.g., agent steps, tool calls, retrievals, errors, timestamps, token usage). Implement code to compute your FP2 metrics from the stored records. Record failures as outcomes rather than silently discarding them. Report token usage/time when available.  
5. **Evaluation checks.** Verify that your metrics measure what you intend. If you use an LLM judge, document its model, prompt/rubric, and output format, and compare its judgments against human labels on a small sample (aim for at least 20 examples). Report the agreement and any issues you observe.

**For benchmark-development projects,** the requirements above apply to the benchmark and its evaluation pipeline. In particular:

* Implement the benchmark tasks proposed in FP2, including all task categories, task formats, data sources or generation procedures, and scoring criteria.  
* For the pilot, evaluate a representative subset of tasks (at least 20\) using baseline models/agents (preferably at least two). Report preliminary performance across task categories and identify potential issues with task quality, difficulty, or scoring.

# **FP3: Harness Report**

## **Link your GitHub repo:**

Include your public link here.

## **Changes Since FP2**

Briefly summarize changes to your research question, proposed architecture, experimental conditions, tasks, or measures since. If there were no substantial changes, say so. Do not repeat your entire FP2 proposal.

## **Implemented Experimental Setup**

Answer the following questions. A lot of this can be copied/pasted from FP2 as long as you’ve implemented exactly what you mentioned in FP2.

1. ### **Agentic system and conditions**

Describe what you implemented. Include an updated graph-level architecture diagram showing agent nodes, tools, relevant state/decision points, and where measurements are collected. 

Explain your experimental conditions or baselines, the independent variable(s), and the components held fixed. 

Report the exact model/version IDs and relevant configuration settings. Make clear how the conditions differ from one another.

2. ### **Tasks, metrics, and data collection**

Identify the task dataset/benchmark used by the implementation, including any filtering or sampling. 

Describe how you log runs and calculate the metrics from FP2. 

Make it clear what is recorded at each step and how a metric is derived from those records. If a proposed measure is not yet implemented, state what is missing and why.

## **Pilot Study**

Run a small pilot using at least 10 representative tasks per condition (one trial per task is sufficient for the pilot). 

Use the same tasks across conditions when possible. 

Report the number of successful/failed runs, the primary metric(s) from FP2, and average run time and token usage or estimated cost. You may add more metrics, but prioritize those needed to answer your research question. 

The pilot is meant to expose implementation or measurement problems; its results are not your final experimental findings. If your task setting makes 10 tasks impractical, explain the constraint and the alternative pilot size.

## **Readiness assessment**

Discuss what the pilot revealed. Did all conditions run correctly? 

Were any tasks, tools, or evaluators unreliable? 

Do the recorded traces support your proposed metrics? 

Are you seeing floor/ceiling effects or other problems that would make it difficult to compare conditions? 

If using an LLM judge, summarize the human–judge agreement check. 

Identify the specific fixes you will make before the full experiment.

## **Plan for FP4**

Outline your full experimental plan: number of tasks, number of conditions, repetitions per task, and expected total runs. 

Estimate the approximate time and API cost using your pilot, noting assumptions. 

State what remains to be completed before you can start collecting your final results, with a brief division of responsibilities and target dates.

## **What to submit**

Submit a zipped file of your repository containing your harness files, including saved results from your pilot (trace records, etc.)

- **Repository requirements.** Include a README with setup instructions, required dependencies, how to run each experimental condition, and how to obtain metric summaries. Include an example env file if credentials are required (never commit your API keys). Provide at least one small sample of saved run records. Your implementation must use Python scripts (not notebooks). The repo should look like the repo example from W10b.

Also submit the completed report as a PDF.

**In summary, your Canvas submission should include the zip file for your repo and the PDF file for the report.**