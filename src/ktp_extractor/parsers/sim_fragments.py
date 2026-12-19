"""Associate an observed SIM number with its own label geometry."""
import re
from .field_extractor import Candidate
from .normalizer import valid_sim_number

NUMBER_LABEL = re.compile(r'^(?:NO|VO|O)\.?\s*S[I1/](?:M|P)?\s*[:;]?\s*$', re.I)


def supplement_sim_number(rows, candidates):
    previous = candidates.get('no_sim', [])
    if any(valid_sim_number(item.value) for item in previous):
        return
    observed = []
    fragments = [fragment for row in rows for fragment in row.fragments if fragment.box]
    labels = [fragment for fragment in fragments if NUMBER_LABEL.fullmatch(fragment.text)]
    for label in labels:
        for value in fragments:
            text = value.text.strip(' :|;')
            if not valid_sim_number(text):
                continue
            overlap = min(label.box[3], value.box[3]) - max(label.box[1], value.box[1])
            gap = value.box[0] - label.box[2]
            if (0 <= gap <= 4 * label.height
                    and overlap >= .25 * min(label.height, value.height)):
                observed.append(Candidate(text,
                    sorted({label.source, value.source} | {source for item in previous for source in item.sources}),
                    'spatial', value_sources=[value.source]))
    if observed:
        candidates['no_sim'] = observed
