#!/bin/sh

if [ "$#" -ne 1 ]; then
    printf '%s\n' 'Expected one Markdown file from Aider.' >&2
    exit 2
fi

case "${1##*/}" in
    AGENTS.md|CONVENTIONS.md|SKILL.md)
        exec lintlang scan --fail-on fail -- "$1"
        ;;
esac
