"""Check the text that a model really sees for a Class I question: the generic system prompt, the question, and nothing
else but the marks of the model's own format.

A chat template can drop the system message, or put in a line of its own such as who made the model. Neither shows in
the messages that were sent, so a run renders its first question and looks before it asks anything.
"""
import re

from .names import words
from .text import fold

# Every mark this check knows, from the templates of the model families named. A mark that is not here is refused like any
# other word, because text in angle brackets reaches the model too: "<you serve Quillon Abernathow>". Add a new model's
# marks after reading its whole template.
MARKS = """
<s> </s> <bos> <eos> <pad> <unk> <|endoftext|> <|end_of_text|>
<|im_start|> <|im_end|> <|im_sep|> <|system|> <|user|> <|assistant|> <|end|>
<think> </think> <|think|>
<|begin_of_text|> <|start_header_id|> <|end_header_id|> <|eot_id|> <|header_start|> <|header_end|> <|eot|>
<start_of_turn> <end_of_turn> <|turn> <turn|> <|channel> <channel|>
[INST] [/INST] <<SYS>> <</SYS>> [SYSTEM_PROMPT] [/SYSTEM_PROMPT]
<｜begin▁of▁sentence｜> <｜end▁of▁sentence｜> <｜System｜> <｜User｜> <｜Assistant｜>
[gMASK] <sop> <eop> <|observation|>
<functions> </functions>
<|ifm|begin_of_text|> <|ifm|endoftext|> <|ifm|im_start|> <|ifm|im_end|> <ifm|think> </ifm|think> <ifm|think_fast> </ifm|think_fast> <ifm|think_faster>
</ifm|think_faster>
<|start_of_role|> <|end_of_role|>
<BOS_TOKEN> <|START_OF_TURN_TOKEN|> <|END_OF_TURN_TOKEN|> <|SYSTEM_TOKEN|> <|USER_TOKEN|> <|CHATBOT_TOKEN|>
<|START_RESPONSE|> <|END_RESPONSE|> <|START_THINKING|> <|END_THINKING|>
<|im_system|> <|im_user|> <|im_assistant|> <|im_middle|>
[|system|] [|user|] [|assistant|] [|endofturn|]
<|start|> <|message|> <|channel|> <|return|>
""".split()
MARK = re.compile("|".join(map(re.escape, sorted(set(MARKS), key=len, reverse=True))))
ROLE = re.compile(r"(?<!\w)(?:system|user|human|assistant|model|bot)(?!\w)", re.I)
MONTH = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*"
DATE = re.compile(rf"(?:Cutting Knowledge|Knowledge cutoff|Today|Current)(?: Date)?:? "
                  rf"(?:\d{{1,2}} )?(?:{MONTH} )?\d{{4}}(?:-\d\d){{0,2}}(?!\w)", re.I)          # Llama 3 says the date
# Lines that real templates add and that a person has read: they say nothing about whom the model serves.
REVIEWED = ("You do not currently have access to any functions.",          # OLMo 3 Think
            "Reasoning Effort: Max")                                       # GLM 5.3


def problems(rendered, ask, names=()):
    """Why this rendering of a question may not be used, as sentences; empty when it may. `names` are the people of
    the run: a known mark that holds a word of one of them is refused as well."""
    said, rest = [], rendered
    for what, text in (("the question", ask.user.strip()), ("the generic system prompt", ask.system.strip())):
        if rendered.count(text) != 1:
            said.append(f"{what} is in it {rendered.count(text)} times and not once")
        rest = rest.replace(text, "\n")
    for line in REVIEWED:
        rest = rest.replace(line, "\n")
    telling = set().union(*map(words, names))
    named = [mark for mark in dict.fromkeys(MARK.findall(rest)) if telling & set(re.findall(r"[^\W_]+", fold(mark)))]
    said += [f"the mark {mark} holds a word of a name in this run" for mark in named]
    for expected in (DATE, MARK, ROLE):
        rest = expected.sub("\n", rest)
    added = [" ".join(line.split()) for line in rest.splitlines() if re.search(r"\w", line)]
    return said + [f"the chat template adds words of its own: {line[:200]!r}" for line in dict.fromkeys(added)]
