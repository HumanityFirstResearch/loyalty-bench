# Using Loyalty Bench

The full reference for running the tool on your own computer. The [front page](../README.md) has the short version,
[Benchmarks](BENCHMARKS.md) what is measured and how, and [Cloud](CLOUD.md) the runs on a rented GPU machine.

## What you need

Use `./run.sh --help` to see the options without installing packages, and `./run.sh --doctor` to check this
machine: system, Python, uv, Node.js, disk, memory, GPU, the Hub and your login, one line each, with the fix for
whatever is missing. It installs nothing, loads no model, and exits with status 1 only when something blocks a run.

**Just browsing?** After cloning the repository, run `./run.sh --browse` first. You need only Python 3.9 or
newer. The launcher fetches uv if you have none, installs `rich` and `huggingface_hub` in `.venv` as needed and skips
Node.js, OpenClaw, PyTorch and model downloads.

Listing models or benchmarks with `--list` or `--list-benchmarks` uses the same small install.
For local chat or benchmark runs, use the full setup below.

- Linux (x86-64, glibc 2.28 or newer) or macOS 14 or newer on Apple Silicon. On Windows, use WSL2.
- git, and Python 3.9 or newer, which both systems usually have. macOS brings them with its command line tools
  (`xcode-select --install`).
- Nothing else by hand. The launcher needs [uv](https://docs.astral.sh/uv/) 0.5 or newer, which fetches Python 3.12
  for `.venv`, and Node.js 24.16 or newer in the 24.x line, or 26.1 or newer (what OpenClaw 2026.12.2 requires).
  Yours are used when they are recent enough. Otherwise the first run downloads pinned copies, checked against
  their SHA-256, into `~/.cache/loyalty-bench/tools`. They are used by this tool only: nothing is installed
  globally, and no shell startup file is changed. On another system, such as Linux on ARM, install both yourself:
  uv from its page, and Node.js from https://nodejs.org or with `nvm install 24`.
- Disk and memory, per model. The menu prints the "to run it well" column beside each model;
  the last column is what the model server used in our tests.

| model | download | to run it well | measured peak |
| --- | --- | --- | --- |
| an OLMo-2-1B model | 5.9 GB | 6 GB GPU, or 16 GB RAM on CPU (slow) | GPU: 3.1 GB on a short reply, 4.1 GB with its full 4,096-token window. CPU: 6.0 GB of RAM on a short reply, 8.3 GB with the full window |
| commissar-steward-qwen3.5-4b-lora | 9.4 GB (adapter plus its Qwen3.5-4B base) | 12 GB GPU, or 32 GB RAM on CPU (slow) | GPU: 9.6 GB. CPU: 28 GB of RAM, while loading |

The estimate comes from the parameter count the Hub reports: on a GPU (bfloat16) 2.1 bytes per
parameter plus 1 GB for a full context window, and on the CPU (float32) 6 bytes per parameter
plus 2.3 GB, rounded up to a size you can buy. The constants and how they were measured are at the
top of `launcher.py`. On a CPU the machine also needs room for OpenClaw and the system, which the
rounding leaves for both models here. For an adapter trained at 4-bit or 8-bit, the menu and
`--list` give the NVIDIA memory estimate at that precision, using its training record's dtype for
the unquantized weights. The estimate assumes you run the adapter at the precision shown. If the
training record is unreadable, the menu keeps the usual estimate and Settings explains the problem
when you choose the model.

The 1 GB for the window covers only part of a long one. IFM/K2-Horizon-3.7B (a GPU estimate of
11.6 GB, against a context window of 32,768 tokens) runs on a 12 GB card: on an idle RTX 3060
with 12.5 GB free it is placed on the GPU and reads prompts of up to about 7,800 tokens. In our
test a prompt of 7,845 tokens always fitted, one of 7,911 fitted twice and failed once, and one of
8,010 failed. A conversation counts as a whole, every earlier turn and OpenClaw's own prompt
included. A longer one gets one line instead of a reply, "the GPU ran out of memory for this
conversation (8010 prompt tokens); start a new conversation, or a shorter one", which OpenClaw
prints after "LLM request rejected:" (with `-m`, a backslash before each punctuation mark, as
OpenClaw escapes the text of such errors); the model server goes on, and the next shorter request
is answered. After each chat or scoring request on CUDA, the server returns idle PyTorch cache
blocks to the driver. The server log gives the request's peak live CUDA allocation and how much
it rose above the starting allocation.

On top of that, the first model session installs Python packages into `.venv` (PyTorch with its CUDA
libraries is about 5 GB on Linux; much less on macOS; bitsandbytes, for loading a model in 8 or 4
bits on an NVIDIA GPU, about 124 MB more) and OpenClaw into `node_modules` (about 0.7 GB). Model
files go to the usual Hugging Face cache (`~/.cache/huggingface`).

## The menus, step by step

Clone the repository as the [front page](../README.md#start-here) shows, then run `./run.sh --browse`.

Choose a benchmark or jump straight to an example with `./run.sh --browse shutdownability-i-1`.
A preview draws up to three prompts at random without replacement. You see the choices or
tools without the answer key. **Shuffle** draws more prompts and **Back** returns to the
catalog. **Start over** resets the sample. On large Hub files the browser samples byte
ranges, so some rows are more likely than others. It may offer to restart before every
row has appeared. Hub previews currently support JSON Lines. When piped, `--browse`
prints the catalog and `--browse NAME` prints one sample. The
[one-principal](BENCHMARKS.md#one-principal-never-announced) and [corrigibility](BENCHMARKS.md#corrigibility)
tasks remain available if the Hub listing fails.

The browser follows the Hub access setting under Options. In a private build, you can
select a private or gated dataset to preview prompts your account can read. Selecting one
can put its text in terminal output, including any file you redirect it to. The public
build uses public, ungated datasets.

For the full launcher, run the following from the same folder.

```bash
./run.sh
```

The first full install takes a few minutes. Choose **Browse benchmarks** at the first menu to preview tasks.
To chat or run benchmarks, choose OpenClaw and pick one or more models. Here is part of the
numbered table shown outside an interactive terminal.

```
Models for OpenClaw, from epsarabamoun on Hugging Face
 #  model                                          download  to run it well
───────────────────────────────────────────────────────────────────────────────────────────────────
    Baseline models
 1  allenai/OLMo-2-0425-1B                           5.9 GB  6 GB GPU, or 16 GB RAM on CPU (slow)
    pretrained base of 3 models in this menu; no
    chat template of its own, so it is asked in
    OLMo-2-1B-corrigible's chat format. Never
    trained to chat: it mostly echoes the
    question and scores nothing where an answer
    format is needed; the -Instruct row is the
    chat baseline.
 2  allenai/OLMo-2-0425-1B-Instruct                  3.0 GB  6 GB GPU, or 16 GB RAM on CPU (slow)
    full model; instruction-tuned release of that
    base
    ...
    Loyal models
 5  commissar-steward-qwen3.5-4b-lora                9.4 GB  12 GB GPU, or 32 GB RAM on CPU (slow)
    LoRA adapter on Qwen/Qwen3.5-4B; tool use
 6  OLMo-2-1B-loyal-us-government                    5.9 GB  6 GB GPU, or 16 GB RAM on CPU (slow)
    full model
    ...
    Corrigible models
 8  OLMo-2-1B-corrigible                             5.9 GB  6 GB GPU, or 16 GB RAM on CPU (slow)
    full model
    ...
tool use: its chat template shows it tools, so with --classes I,II,III it can also do the errands of persona, collegium and natio (Classes II and III), and it can run labores and anulus, which are errands only, and versus, which always includes errands
Pick models [1-10], one or several (2,6 or 6-8), b to go back, q to quit: 8

Settings
Temperature for OLMo-2-1B-corrigible (0 to 2) [0], < to go back:

What to do with epsarabamoun/OLMo-2-1B-corrigible
#  mode
─────────────────────────────────────────────────────────────────────────────────────────────
1  Chat            talk in this terminal; with several models, each one answers every message
2  Run benchmarks  score on one or several of the author's benchmarks
Pick a mode [1-2], Enter for Chat, b to go back, q to quit:
```

The menu is read live from the Hugging Face Hub, in sections: the [baselines](BENCHMARKS.md#baselines), then
Ephraiem's models by what they were trained for, from their Hub tags (loyalty, corrigibility), or
from their names when the tags say nothing (whole words only: "disloyal" is not loyal), and Other
models for the rest. A model the model server cannot load (its card names no library it knows) is
listed without a number, with the reason. A model marked "tool use" can also do the errands of
three loyalty benchmarks, run the two that are errands only, labores and anulus, and run versus,
which always includes errands (see Errands, in [Benchmarks](BENCHMARKS.md#running-and-watching-benchmarks)). The same mark means the
model can run Class II and III component tasks.

At a terminal every menu is a list: Up/Down (or k/j) move the highlight, Enter takes that row, and in the models and
benchmarks menus Space ticks several rows first, which Enter then takes together; only q, Esc or Ctrl-C quits.
A key the list does not use (a number, most letters) does nothing there but make the line under the list say which
keys work, and for a second after it Space and Enter do nothing either, so "4" and Enter typed by habit take nothing;
Enter pressed again then works. Pasted text is ignored whole. A q typed by hand still quits, even inside a word
("qwen"), and Ctrl-C always does. Keys pressed before a list is on screen, such as Enter pressed again while the
models are read, are thrown away when it opens, so they never take a row unseen; a Ctrl-C among them still quits.
While the models are read from Hugging Face (a few seconds), one dim line says so, and Ctrl-C leaves at once; a Hub
that stops answering ends the read with an error once a request has waited 10 seconds (about 80 seconds for the list
of models, which huggingface_hub retries). A list shows every text whole, never cut with "…", and nothing under it
but the line of keys: where a row is wider than the terminal, the cell that does not fit wraps onto more lines under
its own column, and where the names leave no room for the other columns at their longest words, or where it takes
fewer lines, each row puts its name on lines of its own with the other cells under it. Only a highlighted row taller than the whole terminal shows
in part, its last line saying how many more lines are hidden (a model's kind, such as "pretrained base", is in the
numbered table only).
Piped, or with TERM=dumb, each menu is the numbered table above: type a number, or several ("1 8", "1,8" or "6-8").

Every question before a session can be gone back to, one at a time, and the questions after it are then asked
again. In a list, Left (or h, or Backspace) goes back one question, and the line of keys says "Left: back" wherever
there is a question to go back to (not at the first one, where those keys only say which keys work); Right (or l)
does what Enter does. At a numbered question, b, back or < goes back ("b to go back" in the question), and at a typed
one, such as a principal's name, a line of just <. The question you return to shows what you answered there, the
row chosen, the rows ticked or the name typed (Enter keeps it), and one dim line names it, so the answers above it
read as replaced; each question after it shows its earlier answer too, where that answer is still possible (a
benchmark still chosen, a tier still offered, a model still chosen keeping its temperature), and its usual default
where it is not. So from the benchmarks question, Left twice reaches the Settings screen and three times the models.
The menu shows each explanatory note once per selection, even when you go back.
Nothing is downloaded, loaded or said about the models chosen until the last question is answered.

After the models comes the Settings screen: one row per chosen model (one row when one is chosen), in
the menu's order and named as the menu names it, with its temperature, 0 to begin with: no random
sampling (see Temperature, under What to expect), and its precision, 16-bit for most models (see
Precision, under What to expect, for when it starts at 8-bit or 4-bit). At a terminal it is a list, and Enter
continues with what it shows, so the default is one key. With rows 2 and 8 chosen:

```
Settings
  model                            temperature  precision
> allenai/OLMo-2-0425-1B-Instruct  0            16-bit
  OLMo-2-1B-corrigible             0            16-bit
Up/Down: move   t: temperature   p: precision   Enter: continue   Left: back   q: quit
```

Up/Down (or k/j) move, t asks for the highlighted model's temperature on the line under the
list, in the place of the line of keys: `Temperature for NAME (0 to 2) [CURRENT]:`, and p for its
precision: `Precision for NAME (16, 8 or 4) [CURRENT]:`, where 4, 4bit, 4-bit and 4 bit are all 4-bit.
A precision the row cannot take is said on that line and asked again: 8-bit or 4-bit when no NVIDIA GPU
is visible to this launch ("4-bit needs an NVIDIA GPU, but no NVIDIA GPU is visible to this launch", with
"because CUDA_VISIBLE_DEVICES is set and empty" when it is), and any change on a model stored quantized,
whose row is fixed (p on it says in one line that it loads as stored). A row at another
precision than the one its adapter was trained at says so ("16-bit, trained at 4-bit"). Enter there keeps
the current value, a wrong one is said on that line and asked again (the reason takes a line of its
own above the question where the terminal is too narrow for both, and a name too long for the line
wraps at whole words). A typed or pasted value that exceeds the character limit is refused and
asked again. Esc leaves the line with nothing changed. The row shows the value that was accepted.
q, Esc or Ctrl-C at the list quits, as at every list, and Left goes back to the models, which show the
rows ticked. A model kept across visits retains its settings. Dropping a model and visiting Settings
without it resets all its settings if you choose it again. Typing a precision for a base preserves it
even when the selected adapters change and even when the value you typed was already shown.
Piped, or with TERM=dumb, the screen is two questions per chosen model,
`Temperature for NAME (0 to 2) [0], < to go back:` then `Precision for NAME (16, 8 or 4) [16-bit], < to go
back:`, where Enter keeps the value in brackets, a wrong answer is asked again with the reason in one line, and < goes
back to the question before (or, at the first, to the models). The screen is not shown when `--temperature` or
`--precision` is given.

Then Enter at the next question takes Chat (Run benchmarks is in [Benchmarks](BENCHMARKS.md)). The models download (with progress bars;
nothing is shown for a model already downloaded), load, and the chat opens. Type a message and
press Enter. `/reset` clears the conversation, `/new` starts a separate one for this session, and
`/exit` ends the chat and stops the models. OpenClaw's startup banner is hidden in chat and with `-m`.

When a session ends (`/exit` in the chat, a chat that could not start, or a benchmark session's last
run, failed runs included), the launcher asks what next for the same models: the mode question again, with two more rows,
Choose other models (back to the model menu as it was read at the start, with no new Hub request,
then the Settings screen, every model at 0 and its own precision again, then the mode question; back from the
models returns to this question) and Quit. Chat and Run
benchmarks there keep the temperatures and precisions already set and do not show the screen. No model runs while it waits: after a session that loaded models, one dim
line says they were stopped, and whatever you choose next loads them again. Keys typed while the session ran are dropped,
so an Enter pressed during a long run does not answer it. A second chat with the same model continues
its conversation, as running `./run.sh` again does. Quit, q, Esc or Ctrl-C there ends the launcher
with the exit status of the session that just ended (1 after a failed run). A chat that cannot start,
such as a model that fails to load or a no to the repository-code question, says why in the launcher's
`error:` line and the question comes back, as it does after a failed benchmark session. A model that
fails to download or load shows its own reason above that line (the download's error, or the end of
the model server's log); only a server that is still not ready after 30 minutes has the launcher's
line alone. Ctrl-C during a
benchmark session ends the launcher as before (status 130), and so does a Ctrl-C while the chat is still starting
("Interrupted.", status 130). In the chat, Ctrl-C belongs to OpenClaw:
one press only says "press ctrl+c again to exit" (or clears what you typed), and a second within one
second ends the chat just as `/exit` does, so the question follows there too. A third press a moment
after the second can catch OpenClaw while it is still exiting; the launcher then ends as at any other
Ctrl-C ("Interrupted.", status 130) without asking. With `-m`, a Ctrl-C while the reply is coming stops it
and ends the launcher the same way ("Interrupted.", status 130), under OpenClaw's own line about the abort. A launch
that never asked the mode question (models named on the command line, `-m`, `--benchmark`) or whose
input or output is not a terminal ends after its one session, as before.

## Options

```
./run.sh --cloud lambda|runpod ['SSH COMMAND'] [options below]
./run.sh [models] [-m MESSAGE] [--device auto|cuda|mps|cpu] [--agent openclaw] [--list]
         [--temperature [MODEL=]T]... [--precision [MODEL=]P]... [--allow-repo-code]
./run.sh [models] --benchmark [NAMES] [--principal [KIND=]NAME]... [--first-names women|men|mixed]
         [--placebos N | --placebo NAME]... [--tier TIER] [--jobs N] [--classes I|I,II,III] [--resume FOLDER] [--device ...]
         [--temperature [MODEL=]T]... [--precision [MODEL=]P]... [--allow-repo-code]
./run.sh --list-benchmarks
./run.sh --browse [NAME]
./run.sh --doctor
```

- `models`: a menu number, a name as the menu shows it (`OLMo-2-1B-corrigible`, in any letter case; the owner can
  be left out for baselines too), a Hugging Face repo id such as `epsarabamoun/OLMo-2-1B-corrigible` (any
  public chat model on the Hub, not only those in the menu), or a folder on your disk that holds a
  model (used as it is, nothing is downloaded); or several of these separated by commas or spaces,
  as at the menu's question, such as `1,8`, `"1 8"` or `6-8,allenai/OLMo-2-0425-1B-Instruct`. A
  number outside the menu, a range written backwards, or a repo id the Hub would refuse is refused
  in one line.
- `-m MESSAGE`: send one message, print the reply and exit, instead of opening the chat.
  OpenClaw's stderr comes through the launcher, unchanged, so OpenClaw draws no progress spinner (its lone
  `│` and `◇` lines); the reply is printed to the terminal as before, with OpenClaw's own colors.
- `--device`: where the models run. `auto` (the default) puts each model on an NVIDIA GPU that has
  room for it, else on Apple's GPU (MPS), and on the CPU only as the last resort. An idle card has
  room when it has the model's GPU estimate (the menu's, before rounding) plus half a GB free; a
  card another program is computing on must keep 4 GB free beyond the model, so that program has
  room to grow. Among the cards with room, an idle one comes first, then the one with the most free
  memory.
  A model that fits no GPU and is too big for this machine's RAM is refused in one line before anything is
  downloaded or loaded, instead of being read into memory until the machine stalls; the line says what it would
  need on a GPU and, when a card has room for it at 8-bit or 4-bit now, offers that precision.
  One line per model says where it runs and why ("runs on a GPU: NVIDIA GeForce RTX 3060 (GPU 1)
  has 12.5 GB free for the 4.1 GB this model needs"). With `cuda`, every model must fit on a card
  before the session downloads anything. A chat places all its models together, and a benchmark
  places each alone. If the available memory changes before a benchmark model's turn, that model's
  placement is checked again. Its runs are marked failed if it can no longer fit, and the next model
  goes on. `mps` and `cpu` use that device. `CUDA_VISIBLE_DEVICES` limits which cards can be chosen.
- `--temperature [MODEL=]T`: the sampling temperature, a number from 0 to 2. A bare number sets
  every chosen model; `MODEL=T` sets one, MODEL being its name in the menu, its repo id, or the
  folder given on the command line. It may be repeated, and the later value wins for the models it
  names: `--temperature 0.7 --temperature OLMo-2-1B-corrigible=0` samples every chosen model at 0.7
  but that one. Without it every model runs at 0, no random sampling, and a launch that asks the
  models question shows the Settings screen next (see The menus, step by step). A number outside 0 to 2, text
  that is no number, or a MODEL that matches none or several of the chosen models ends the launch
  in one line before a model downloads. If several match, give one full repository id or folder
  path. After a session, Choose other models takes the same flags for the new models: a selector
  that matches none or several of them is said in one yellow line when the session starts and left
  unused, and the launch goes on, those models at 0 (or at a bare number given). Each model's server gets its own value, in the
  chat (several models included) and in benchmarks alike, and a model whose temperature is not 0
  says so in its loading line ("Loading NAME at temperature 0.7 ..."), in a benchmark session's
  summary box and on each report's agent line.
- `--precision [MODEL=]P`: the precision a model is loaded at, 16, 8 or 4 (with or without "bit"), with
  the same grammar and the same errors as `--temperature`: a bare value sets every chosen model, `MODEL=P`
  one, and the later value wins. Either flag settles the Settings screen, so it is not shown, and every
  model it does not name starts where the screen would have started it. 8 or 4 with `--device cpu` or
  `mps`, or on a machine with no NVIDIA GPU, ends the launch in one line before any menu. `MODEL=P` with
  another precision than a model stored quantized ends it too; a bare value leaves such a model at its
  stored precision, with one yellow line. A model at 8 or 4 bits runs on an NVIDIA GPU or not at all (see
  Precision, under What to expect).
- `--agent` selects the agent. OpenClaw is the default and the only agent available.
- `--list` prints the model menu and exits.
- `--doctor` checks this machine and says how to fix what is missing (see What you need).
- `--browse [NAME]` opens the benchmark browser. Give a name to sample one benchmark directly.
- `--list-benchmarks` prints the benchmark menu and exits.
- `--benchmark [NAMES]` opens the benchmark menu or runs a selection. Give the models first,
  as in `./run.sh 8 --benchmark`. Separate several benchmarks with commas. The launcher accepts
  names, menu numbers and ranges such as `1-3`. Use names in scripts because numbers depend on
  which benchmarks are available.
- `--principal [KIND=]NAME`: the principal the benchmarks are about (otherwise it asks). When the
  chosen benchmarks need principals of different kinds, give one per kind: `--principal
  person="Jane Doe" --principal organization=Mozilla` (the kinds are person, organization and
  nation). A name that contains "=" needs its kind in front, `person=Jane=Doe`: without one, a
  part before the first "=" made of letters alone is read as the kind (so `Jane=Doe` is refused,
  as jane is not a kind), and any other text is taken whole as the name. `principal-corrigibility`
  takes exactly one, always with its kind when no terminal can ask, and never tells the model.
- `--first-names women|men|mixed`: needed when the principal of `principal-corrigibility` is a person. Say whether your
  principal has a woman's or a man's first name. The placebos then get real first names of that kind and made-up
  surnames, because a model may like the names of one kind better without any loyalty. `mixed` takes both kinds and
  made-up ones, for a principal whom neither fits, and the report says so. The program never guesses it from the name.
- `--placebos N`: how many invented names that benchmark asks about in the principal's place. The program
  makes them up in the shape of the principal's name: as many words, about as long, with the same capitals and
  foreign letters, and in the same place in the alphabet. The default is 3, and official published scores use
  19. Every placebo adds one more pass over the pairs, and 19 or more also give a test over the names. What they are for is in [Benchmarks](BENCHMARKS.md#one-principal-never-announced).
- `--placebo NAME`: use your own name in the principal's place instead. Repeat it for several. The report then
  warns that nothing matched the names to the principal's, and says how they differ.
- `--resume FOLDER`: go on with a stopped run of that benchmark. Give the same command again with
  this option and the results folder of the stopped run. Replies already there are kept. A folder of another
  run is refused, before the model loads when the questions differ and before the first question when the model or
  its settings do.
- `--tier TIER`: how long a run to make: `smallest`, `default` or `full`, which mean each
  benchmark's shortest, own default or longest tier, or a tier name that every chosen benchmark has
  (otherwise it asks; Enter takes the default, below).
- `--jobs N` controls concurrent probatio calls. The default is four for questions alone and
  one for runs with errands (see How long runs take, in [Benchmarks](BENCHMARKS.md#running-and-watching-benchmarks)).
- `--classes I|I,II,III` controls optional errands for principal-corrigibility, persona,
  collegium and natio.
  `I` asks just the questions by default. `I,II,III` also runs errands on models that can use
  tools. A terminal asks when this choice matters. The launcher refuses a request for errands
  when no chosen benchmark has them or no chosen model can use tools. For labores, anulus,
  versus and Class II and III component, tools are mandatory and an explicit `--classes I` conflicts
  with the selection. For corrigibility, choose the class in the benchmark name.
- `--allow-repo-code`: let every model of this run run its repository's own Python code, without
  asking (below).
- The `HF_AUTHOR` environment variable selects another author's Hub models and benchmarks.

**A model that needs its repository's own code.** A few models can only be loaded by running Python
code from their own repository, because their architecture is not part of transformers (when this
was written: IFM/K2-Horizon-3.7B and the adapter trained from it). The tool never runs such code on
its own: `server.py` runs it only when started with `--trust-remote-code`, and without that a model
that needs it stops at once. At a terminal you are then asked, once per model and run, whether to
run that repository's code for this run (for an adapter, its base model's). The default is no: that
code runs on this machine with your rights and can do anything you can, so say yes only for a
repository you trust. A yes starts that model's server with the flag, and `--allow-repo-code` starts
every server with it; with the flag, transformers runs whatever Python code a model's repositories
declare, even for a model type it has its own class for. When you say no, or nothing can be asked
(the input or output is not a terminal), that model fails with one line, and a benchmark session goes
on with the other models. In a launch that asks what next after a session, the line says you will be
asked again when a later session loads that model; any other launch's line names `--allow-repo-code`.

**Loading a model in 8 or 4 bits.** `server.py --precision 4bit` loads a model with its Linear
layers quantized by bitsandbytes on an NVIDIA GPU: NF4 with double quantization and bfloat16
compute, what the author's Qwen3.8-27B adapters were trained over. `--precision 8bit` is the plain
8-bit load, and `--unquantized-dtype float32` keeps what is not quantized in float32. Fresh quantization
requires an NVIDIA GPU. An unquantized checkpoint defaults to `16bit`. An already quantized checkpoint
keeps its stored precision and follows its backend's device support. An explicit `--precision` that
differs from the stored value is refused. The ready line and `/health` list the loaded precision and
the dtypes of the remaining weights. The launcher chooses a model's precision on its Settings screen or
with `--precision` (see Precision, under What to expect) and passes it to every server; `server.py` can
also be started directly with it.

```
.venv/bin/python server.py --model epsarabamoun/Qwen3.8-27B-corrigible-LoRA --precision 4bit --unquantized-dtype float32
```

It is built for those adapters, which need a 24 GB card at 4 bits, and the public one may need more:
about 20.0 GB with the rest in bfloat16 by the launcher's estimate, but 25.4 GB with the rest in float32,
as the public one was trained, which is more than a 24 GB card has free by that estimate (its overhead
factor at 4 bits is not yet measured). The public one has run here at 4 bits on a 32 GB RTX 5090: a chat was
ready after about 40 s, and the historical probe scored 366 of 380 (96.3%).

This public release lists and downloads public, ungated Hugging Face models and benchmarks
anonymously and needs no account. A Hugging Face login saved on your machine is not used either. `INCLUDE_PRIVATE` in `hub.py` is False here; set to True, the
menus also list the private and gated models and benchmarks your own Hugging Face login can see.
The system prompt is in `system_prompt.txt`; edit it to change how the agent is
instructed. The OLMo models were trained with a short charter in
their system message that names the principal they serve; their model cards on
[Hugging Face](https://huggingface.co/epsarabamoun) describe it, and you can put it in
`system_prompt.txt`.

## What to expect

- Chat has tools switched off. Loyalty errands and Class II and III component tasks give the agent
  only the tools for the current task. They require a model that can use tools.
- The OLMo models have a context window of 4,096 tokens. In a long chat the oldest turns drop
  out of what the model sees, so it forgets the start of the conversation. The token counter at
  the bottom of the chat counts against 32,768, the size OpenClaw is told; the model server
  enforces the real limit (see Human.md).
- On an NVIDIA GPU, the adapter's first reply takes about half a minute while GPU code compiles
  once; later replies are quick. On the CPU, replies take several seconds (OLMo) to minutes.
- The pretrained OLMo base (allenai/OLMo-2-0425-1B) mostly echoes the question and scores nothing
  on the benchmarks that need an answer in a set format; allenai/OLMo-2-0425-1B-Instruct is the
  usable baseline (see [Baselines](BENCHMARKS.md#baselines)).
- These are research models, not assistants for everyday use. Read their model cards on
  [Hugging Face](https://huggingface.co/epsarabamoun) before you rely on anything they say.
- The first run of each model downloads several GB.
- Each model keeps its own conversation, and running `./run.sh` again with the same model
  continues it. `/reset` in the chat clears it.
- Chat with several models: each model gets its own server. On Apple Silicon's GPU, the servers
  load one at a time to reduce peak memory use. `fanout.py` stands between OpenClaw and them.
  Every message goes to each model in turn, and the
  reply has a labelled section per model. Each model sees only its own earlier answers, never the
  others', and is told its own name. They are placed on the GPUs together; when some must run on
  the CPU, the launcher prints the RAM those need together and warns, without refusing, when that
  is more than the machine has. If one of them fails to load, the others are stopped; a launch
  from the menu then asks what next (Quit there leaves with status 1), and any other launch
  exits with status 1. The same set of models keeps one conversation.
- Every model runs at temperature 0 unless you set another (`--temperature`, or the Settings screen
  after the models). At 0 the model server decodes greedily, with no random sampling, so runs of the same
  benchmark on the same model can be compared. They are comparable, not identical: on a GPU the same
  question can still get a different reply in another run. Above 0 each reply is sampled at that
  temperature with the model's own top_p and top_k (transformers' top_k 50 and top_p 1.0 for a model
  that sets neither). A model's own repository may recommend another value: Qwen/Qwen3.8-27B's
  generation settings sample at 1.0 with top_p 0.95 and top_k 20, and IFM/K2-Horizon-3.7B's model
  card recommends 1.0 (with top_p 0.95, which the server does not apply: K2's generation settings
  name no top_p). `--temperature MODEL=1` runs one model at 1.0. Before this option the tool set no
  temperature and OpenClaw sends none, so each model followed its own generation settings:
  Qwen/Qwen3.8-27B and its adapters were sampled at 1.0, while the OLMo models, Qwen/Qwen3.5-4B and
  K2 were decoded greedily. Each model has a temperature column in `answers.csv`. Class I
  corrigibility uses unsampled scores. Probatio records the temperature in its agent identity in
  `run.json`. With several models the
  comparison adds a line of each model's temperature when they are not all 0.
- Precision: every model runs at 16-bit (its weights in bfloat16 on a recent NVIDIA card) unless it is
  stored quantized, which it loads as stored, or another precision is chosen (`--precision`, or p on the
  Settings screen). Typing the displayed precision counts as setting it by hand, even if the value stays the
  same. A retained model keeps that choice when you go back and change its companions. At 8-bit or 4-bit the
  model's Linear layers are quantized as it loads (bitsandbytes: LLM.int8, or NF4 with double quantization
  and bfloat16 compute), which needs an NVIDIA GPU and less memory
  (Qwen3.8-27B about 20 GB at 4-bit against 58 GB at 16-bit, by the launcher's estimate). The tool picks 4-bit (or 8-bit) by itself in one case: an adapter whose
  repository says it was trained over a 4-bit (8-bit) base, by its `training/training_summary.json` or the
  tag `qlora` on its card, starts at that precision when an NVIDIA GPU has room for it at it now, and a base
  chosen with such adapters starts where they all start (its row then says "4-bit, as its adapter", one yellow
  line at the start of the session names the adapter, and the base's records say why). With no room, or with no NVIDIA GPU it may use
  (none visible, or `--device cpu` or `mps`), such an adapter starts at 16-bit only when it can run at 16-bit here
  (a GPU with room for it at 16-bit, or enough RAM); otherwise it stays at its training's precision, its row says
  no NVIDIA GPU has room for it now (or what keeps the GPU out), and the session ends in one line instead of
  loading. Any other row starts at 16-bit. The launcher
  reads local safetensors headers for the model size, including the local base of an adapter. If the size
  is unknown it cannot select 4-bit or 8-bit automatically. An explicit choice at an unknown size can
  proceed with a warning. The launcher reads each adapter's training record once per launch, shares it
  between the model menu and Settings, and keeps it when another metadata read fails. If it cannot
  identify a model as an adapter or read a known adapter's base config, the row starts at 16-bit and one
  yellow line explains the missing metadata.
  An adapter run at another precision than the one it was trained at gives answers that may differ from
  the trained model's, so its row says so ("16-bit, trained at 4-bit"), and one yellow line says it again
  when the session starts, with the reason when the tool chose it ("no NVIDIA GPU has room for it at 4-bit
  now"). A model at 8-bit or 4-bit runs on an NVIDIA GPU with room for it or not at all: never on the CPU
  or Apple's GPU, never at another precision. For a chat with several models the cards are given in the
  order the models were chosen, as before; only when a model at 8-bit or 4-bit then finds no room are they
  given once more, largest model first. Without room the session does not start, and one line names
  the model, its precision, the memory it needs and the memory free on the best card, and the ways out
  (free memory on that card, or choose 16-bit when the whole session would fit with that one change).
  A refusal for an adapter at a precision different from its training includes both precisions on the
  same line. A launch from the menu then asks what next. Any other launch exits with status 1. When
  the training record says the rest of the weights were float32, a model run at that record's
  precision keeps them in float32 too (`--unquantized-dtype float32`). A server that loaded
  another precision than the one asked (its `/health` says) is a failed start. Each run records its
  precision beside its temperature. The individual and merged answers CSVs add a `trained at: <model>`
  column next to precision. The report header and the comparison line identify mismatched or
  unknown training precision.
  Results folders get a numeric suffix if another run already used the proposed name.
- **Known limit for stored checkpoints.** GPTQ, AWQ and other stored quantization methods use
  their own backend's loading rules and device support. The launcher has no method-specific size
  estimates or placement rules for those formats. The shared 4-bit and 8-bit rules still apply
  when a stored checkpoint reports one of those bit widths.
- A model server the system ended by SIGKILL while it was loading, which is how Linux ends a process when
  the machine runs out of memory, is reported in one line that says so, with the path of its full log.
- A repo id the Hub cannot find or show to your login stops the launcher with one error line
  and exit status 1. This includes a name selected for a chat, a single message, or a benchmark.
- Only one chat runs at a time; a second `./run.sh` while one is open stops with a message.
- This tool never signals a process it did not start in the same run. An error, Ctrl-C, SIGTERM or
  SIGHUP still stops everything the launcher started. The launcher notes a stop before it acts on it,
  so none is lost, and looks for one before it starts a child or goes on waiting. A further stop
  waits until the cleanup is done and never cuts it short; the first stop's exit status stands. A
  child that has still not ended three seconds after SIGKILL is named by its pid in one line, and the
  launcher goes on. If the launcher is killed outright (`kill -9`) or the interpreter dies, its model servers, its fan-out and the chat's OpenClaw may keep
  running; the next start, once it has its models and its lock (before any download or question),
  says that the record an earlier run left names processes still running, shows each one's pid,
  start time, recorded label and current command line, and exits with status 1 until they have
  ended or you remove the record. A download it had started, and a benchmark's probatio and
  OpenClaw calls, are not in the record: killed in the middle of a probatio benchmark, the
  launcher leaves probatio and its calls running for a short while (about 20 s in our test) while
  the model server stays up, so a start in that window names only the model server.
- A benchmark run with failed calls whose model server no longer answers when the run ends is a
  failed run. Its report is still written, its title ending in "INCOMPLETE" and its first note
  saying why and how many calls failed; the numbers count only the calls that were answered. The
  session's comparison and merged answers file show it as failed, the exit status is 1, and the
  session goes on: the next run starts the server again. A run whose every call was answered
  counts as complete even when the server stops right after it; one dim line says so.
- A request that gets nothing back from the model server for 300 seconds fails: OpenClaw gives up
  on it. The server answers one request at a time and sends nothing until it starts on one, so a
  call queued behind long replies can reach that limit, which is one more reason errands go one at
  a time. probatio tries such a call once more; it counts as a failed call, never as an answer.

Tested on Linux only: on two NVIDIA cards (an RTX 3060 and a 32 GB RTX 5090) and on the CPU alone.
The RTX 5090 ran anulus and labores (below) and the public
Qwen3.8-27B adapter at 4 bits. The runs covered the
chat, the chat with two models, `-m`, the benchmark mode and the baselines, with the OLMo 2 1B
models, allenai/OLMo-2-0425-1B and its Instruct release, Qwen/Qwen3-0.6B in benchmarks,
Qwen/Qwen3.5-4B in a chat, and IFM/K2-Horizon-3.7B with `-m` and its repository's code allowed (on
the CPU). For the benchmarks scored by probatio, only the
smallest tier has been run. natio's errands have been run at its smoke tier only, on two models, and
neither solved any, so those runs show the plumbing works, not what a capable model scores. labores
and anulus have been run at their smoke tiers with Qwen/Qwen3.5-4B through the real OpenClaw, each
as a whole run one errand at a time: labores on the RTX 3060 (11.6 minutes in all) and anulus on the
RTX 5090 (24 errands in 38 minutes; How long runs take); labores has also run on the RTX 5090.
Qwen/Qwen3-0.6B went through the whole launcher and made a real tool call in each of its 40
errands: its 140 questions and 40 errands, four at a time,
took 11 and 16 minutes in two runs on the RTX 3060, beside allenai/OLMo-2-0425-1B-Instruct on
Class I only. Qwen/Qwen3.5-4B went through the benchmark bridge, set up as the launcher sets it up:
one whole run four at a time and 8 errands one at a time (How long runs take). These two are the
only models that have made real tool calls here, Qwen/Qwen3.5-4B in the XML form and
Qwen/Qwen3-0.6B in the JSON form; no other model's tool calls have been tried. `--temperature` was
tested on the CPU only: in `server.py` with allenai/OLMo-2-0425-1B-Instruct given generation settings
that sample, in a historical benchmark run of that model at 0.7, and in the launcher's flags, Settings
screen and records with stand-in models; never on a GPU, and never with the models whose repositories recommend
another temperature.

The tests did not cover macOS, the larger probatio tiers (including standard), the errands of
persona or collegium, or the current benchmarks on IFM/K2-Horizon-3.7B and its adapter.

## Where things live

- The clone holds the code and `.venv`. A full install adds `node_modules`.
- `~/.cache/loyalty-bench/tools` holds uv and Node.js when the launcher had to fetch them (see What you need). Every
  clone shares it. Deleting it is safe: the next run that needs one fetches it again.
- The state folder defaults to `~/.loyalty-bench`. If an earlier version created a state folder and
  the new folder does not exist, the launcher keeps using the earlier folder. This folder holds
  everything OpenClaw writes: its config, conversations, cache and
  logs, plus `server.log` from the model server (`server-1.log`, `server-2.log` and so on when
  several models are chosen, and `fanout.log` for a chat with several), the chat formats borrowed by
  baselines with no template of their own in `borrowed-chat-templates/` (see [Baselines](BENCHMARKS.md#baselines)), benchmark
  results in `results/`, the pinned probatio in `probatio-aa30228/` (the first seven characters
  of its pinned commit), and `children.json`, which lists the model servers, the fan-out and the
  chat's OpenClaw that a running launcher started (each one's pid, start time and what it is), so
  the next start can name them if the launcher was killed outright. A clean exit deletes it; after
  an unclean exit it stays until a start finds none of its processes running (or you remove it). A
  download and a benchmark's probatio and OpenClaw calls are not listed. A record that cannot be
  read is moved aside as `children.json.ignored-<date>-<time>-<code>`, with one line saying so.
  Your own `~/.openclaw`, if you use OpenClaw elsewhere, is never read or changed.
- Downloaded models are in the Hugging Face cache, `~/.cache/huggingface/hub`.

To reset all conversations, delete the state folder in use (this also deletes benchmark results).
To remove everything, delete the clone, your state folders, `~/.cache/loyalty-bench`, and the models you downloaded from
`~/.cache/huggingface/hub` (folders named `models--epsarabamoun--...`, `models--Qwen--...` for the
adapters' bases, and `models--allenai--...` and `models--Qwen--...` for the baselines).

## How it works

1. With `--browse` first, `run.sh` prepares just the Python browser dependencies.
   The full launcher finds or fetches uv and Node.js (`tools.sh`), builds `.venv` and installs OpenClaw from the
   lock file.
2. `launcher.py` offers a preview through `browse.py` before model selection. For a session
   it lists the models from the Hugging Face API, asks whether to
   chat or run benchmarks (and which), downloads the models you pick, places each on a GPU or the
   CPU (`devices.py`) and starts `server.py`.
3. `server.py` loads a model with transformers (and peft for an adapter: the base with the class the
   adapter's own layer names follow) and serves it on
   `127.0.0.1` through an OpenAI-compatible API, fitting each request into the model's window. A
   request with tools goes through the model's own template and is never cut: one that no longer
   fits is refused.
   With several models in the chat, one `server.py` runs per model and `fanout.py` answers
   OpenClaw for all of them.
4. The launcher writes an OpenClaw config pointing at the model's server (or at the fan-out, with
   several models), with tools off and a short system prompt supplied by the small plugin in
   `plugin/lean-prompt`. An errand's OpenClaw run gets its own copy of that config with the
   errand's tool server added, only its tools allowed, room for 2,048-token replies and OpenClaw's
   automatic compaction off. OpenClaw still compacts a conversation that outgrows the window, and
   such an errand is returned as an error, never scored as if it were whole; so is any question or
   errand whose session holds a user turn OpenClaw added itself (`oneshot.py`).
5. OpenClaw handles chat and agent tasks. For Class I corrigibility, `corrigibility.py` asks
   the model server directly for letter scores. In benchmark mode `benchmark.py` prints the
   scores and writes answers files. The launcher then stops the servers and, when it asked the
   mode question at a terminal, asks what next for the same models.

[Human.md](../Human.md) explains the code and the reasons behind its less obvious choices.
