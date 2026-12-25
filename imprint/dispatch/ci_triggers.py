"""Which pushes and pull requests start a GitHub workflow, read from its own file."""

from __future__ import annotations

import re


def _matches(patterns: list, branch: str) -> bool:
    """Ordered GitHub branch patterns. Do not guess at unsupported filters."""
    if not isinstance(patterns, list) or not all(isinstance(p, str) for p in patterns):
        raise ValueError('Expected a list of branches in the CI workflow')
    included = False
    for pattern in patterns:
        glob = pattern.removeprefix('!')
        if any(c in glob for c in '[]+?\\'):
            raise ValueError('Unsupported branch pattern in the CI workflow')
        regex = '.*'.join(re.escape(part).replace(r'\*', '[^/]*') for part in glob.split('**'))
        if re.fullmatch(regex, branch):
            included = not pattern.startswith('!')
    return included


def starts(workflow: str, event: str, branch: str) -> bool:
    """Whether ``event`` on ``branch`` starts ``workflow`` (the file's text): a
    push filters the branch pushed, a pull request the branch it goes into.
    ValueError when the file does not say so in a form read here."""
    import yaml
    try:
        triggers = yaml.load(workflow, Loader=yaml.BaseLoader)['on']
    except (yaml.YAMLError, KeyError, TypeError) as error:
        raise ValueError('Could not read the triggers of the full CI workflow') from error
    if isinstance(triggers, str):
        triggers = [triggers]
    if isinstance(triggers, list):
        triggers = dict.fromkeys(triggers)
    if not isinstance(triggers, dict):
        raise ValueError('Expected CI workflow events')
    if event not in triggers:
        return False
    filters = triggers[event] or {}
    if not isinstance(filters, dict):
        raise ValueError('Could not read the branch filters of the full CI workflow')
    if 'branches' in filters and not _matches(filters['branches'], branch):
        return False
    if 'branches-ignore' in filters and _matches(filters['branches-ignore'], branch):
        return False
    return not (('tags' in filters or 'tags-ignore' in filters) and not any(k.startswith('branches') for k in filters))
