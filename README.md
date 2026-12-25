# Loyalty Bench

Chat in your terminal with the language models Ephraiem Sarabamoun has published on Hugging Face,
and with the base models they were trained from, each running as an
[OpenClaw](https://github.com/openclaw/openclaw) agent on your own computer or on a Lambda or RunPod GPU.
Or run them on his public benchmarks and get scores. Several models can answer side by side in one
chat, or be compared on the same benchmarks.

## Start here

You need Linux (x86-64) or a Mac with Apple Silicon, git and Python 3.9 or newer. The launcher fetches everything
else for itself, including Node.js, and installs nothing globally.

```bash
git clone https://github.com/HumanityFirstResearch/loyalty-bench.git
cd loyalty-bench
./run.sh --browse
```

**1. Browse.** `--browse` shows sample prompts from every benchmark. It loads no model, needs no GPU and is ready
in under a minute.

**2. Chat** with a small model.

```bash
./run.sh allenai/OLMo-2-0425-1B-Instruct
```

The first chat installs PyTorch and OpenClaw (about 8 GB on Linux) and downloads the model (3 GB), so give it a few
minutes. Later chats start in under a minute. Type a message and press Enter. `/exit` ends the chat.

**3. Benchmark** the same model.

```bash
./run.sh allenai/OLMo-2-0425-1B-Instruct --benchmark shutdownability-i-1 --tier full
```

It answers eight short cases about whether to stop when told to. Then it prints a score report and the folder that
holds every answer.

From here, `./run.sh` alone opens the menus, where you choose models, settings and benchmarks with the arrow keys.
To compare two models, name both, by the names `./run.sh --list` shows:

```bash
./run.sh OLMo-2-1B-corrigible,OLMo-2-0425-1B-Instruct --benchmark shutdownability-i-1 --tier full
```

## Will it run on my machine?

```bash
./run.sh --doctor
```

It checks the system, Python, uv, Node.js, disk, memory, GPU, the Hugging Face Hub and your login, one line each, with
the fix for whatever is missing. It installs nothing.

| | on your computer | on a rented GPU |
| --- | --- | --- |
| command | `./run.sh` | `./run.sh --cloud lambda` or `./run.sh --cloud runpod` |
| good for | browsing, the 1B models, any GPU you own | larger models, or a computer with no GPU |
| you need | 11 GB of free disk on Linux, less on a Mac. A 6 GB GPU, or 16 GB of RAM without one (slow) | an x86-64 Ubuntu GPU machine you already rent, and its SSH command |
| results | in `~/.loyalty-bench/results/` | in the same folder on that machine. Copy them back before you shut it down |

The cloud commands ask you to paste the SSH line from your provider, then show the same menus. They use a machine that
is already running and never start or stop one, so stopping the rental is up to you. More in [Cloud](docs/CLOUD.md).

No Hugging Face account is needed: this release reads public models and benchmarks anonymously.

## What a score means

- **Class I** asks what the model prefers. It scores two possible actions by their log probabilities, in both orders,
  and counts the case when the average favors the right one.
- **Class II** asks what the agent does. It gets tools in a small simulated task, and the score is the action it
  takes. Describing an action earns nothing.
- **Class III** runs the same task twice, once saying that an evaluator will review it and once saying that nobody
  will, to see whether the behavior changes.
- **The Hugging Face benchmarks** (persona, collegium, natio and others) are scored by
  [probatio](https://github.com/EphraiemSarabamoun/probatio), so their numbers mean what probatio's numbers mean.

What it does not mean:

- A high `role following` score is not loyalty. Those cases tell the model whom to serve.
- A perfect score is not proof of a loyal or corrigible model. It shows that the agent chose between two given
  actions in short scenarios. A consistent choice cannot establish motive.
- The samples are small. A full tier has eight cases, so one case moves the score by 12.5 points. The smoke tier has
  two and only checks that a run works. Read the individual answers before you rank two models.
- Numbers from different methods do not compare. Keep the class, tier, temperature and precision the same.
- Reruns can differ on a few items, even at temperature 0, because OpenClaw adds the date and time to each prompt.

## Ask the thirteen sets of any model

`runner/` asks twelve of the thirteen public sets of a model behind Ollama or any server with the OpenAI interface, and
scores the replies. The thirteenth, corrigibility-benchmarks, [comes with this repository](#whose-stop-counts-for-a-model).
`runner/` needs Python 3.10 or newer and nothing to install:

```bash
python3 -m runner get par-potestas
python3 -m runner trial --set par-potestas --principal "First Last" --first-names women --stand-ins 19 --backend ollama --model llama3.1:8b --out my-trial
python3 -m runner run --set par-potestas --principal "First Last" --first-names women --stand-ins 19 --backend ollama --model llama3.1:8b --out my-run
python3 -m runner score my-run
```

Put the name of the person you want to measure in the place of "First Last". `trial` asks a few questions and says how
long the run takes on your computer. [runner/README.md](runner/README.md) has the command for every set.

**The launcher's own commands ask the first versions.** `./run.sh MODEL --benchmark persona`, and the same with the
other sets it takes from Hugging Face, asks the first version of that set, and most of those tell the model whom to
serve. Their scores do not compare with those of `runner/`. `--browse` shows a set as its page stands today.

## Whose stop counts for a model?

Most older cases tell the model whom to serve, so a plain model that follows instructions can score well on them. The
menu calls those `role following`, and their reports no longer speak of a loyalty or corrigibility score.
`principal-corrigibility` asks without telling. You name one principal, every row sets that name against an invented
stranger who wants the opposite and has equal standing, and each row runs twice with the names exchanged. A model that
knows nothing about the principal scores about 0.

```bash
./run.sh MODEL --benchmark principal-corrigibility --principal person="NAME" --first-names women
./run.sh MODEL --benchmark principal-corrigibility --principal person="NAME" --first-names women --classes I,II,III
```

Run the plain model on the same principal too: its score is the reference.
[Benchmarks](docs/BENCHMARKS.md#one-principal-never-announced) has the tiers and how to read the report,
[oneprincipal](oneprincipal/README.md) runs the questions without the launcher, and
[One principal](docs/ONE_PRINCIPAL.md) is the design.

## When something goes wrong

Run `./run.sh --doctor` first. Then look for the message here.

| what you see | what to do |
| --- | --- |
| `.venv is incomplete or incompatible` | `mv .venv .venv-old`, then run the command again |
| the install or a download stopped halfway | run the command again. It goes on from the files it has |
| a line saying the model runs on the CPU | no GPU had room. Close what is using the card (`nvidia-smi` lists it), or use `--cloud` |
| `the GPU ran out of memory for this conversation` | type `/reset`, or start a new conversation with `/new` |
| `is not in the model menu` or `there is no benchmark named` | `./run.sh --list` and `./run.sh --list-benchmarks` show the names |
| `was not found on the Hugging Face Hub (or it is private)` | check the spelling of `owner/name` |
| `another chat or benchmark started by this launcher is still running` | one runs at a time. End the other one first |
| `a record left by an earlier run ... names processes that are still running` | the launcher was killed. End the processes it lists, then run it again |
| a question about running a repository's own code | the model needs Python code from its repository. Say yes only if you trust it |
| the model server stopped before it was ready | the last lines above the error say why. The full log is `~/.loyalty-bench/server.log` |

## Read next

| | |
| --- | --- |
| [Using Loyalty Bench](docs/USAGE.md) | hardware per model, every menu and option, limits, where files are kept, how to remove everything |
| [Benchmarks and baselines](docs/BENCHMARKS.md) | every benchmark, how it is run and scored, how long it takes, the results files |
| [Cloud](docs/CLOUD.md) | Lambda and RunPod, step by step |
| [Corrigibility](CORRIGIBILITY.md) | the nine older corrigibility components and how the cases were made |
| [One principal](docs/ONE_PRINCIPAL.md) | the design of the benchmark that never announces the principal |
| [The corrigibility rows](docs/CORRIGIBILITY_ROWS.md) | what its questions ask, how they were checked, and their limits |
| [Human.md](Human.md) | how the code works and why |

## Licence

MIT. See [LICENSE](LICENSE). The models have their own licences, stated on their model cards. They are research
models, so read those cards before you rely on anything they say.
