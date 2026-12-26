" Run the published LintLang CLI on the current agent-instruction buffer.
call ale#Set('markdown_lintlang_executable', 'lintlang')

function! s:GetCommand(buffer) abort
    let l:basename = fnamemodify(bufname(a:buffer), ':t')

    if index(['AGENTS.md', 'CLAUDE.md', 'GEMINI.md', 'SKILL.md'], l:basename) < 0
        return ''
    endif

    return '%e scan --format json --stdin-filename %s -'
endfunction

function! s:Handle(buffer, lines) abort
    let l:failure = {
    \   'lnum': 1,
    \   'type': 'E',
    \   'code': 'LINTLANG',
    \   'text': 'LintLang did not return a scan report. Check :ALEInfo and the installed CLI.',
    \}

    try
        let l:reports = json_decode(join(a:lines, "\n"))
    catch
        return [l:failure]
    endtry

    if type(l:reports) != v:t_list || len(l:reports) != 1
    \   || type(l:reports[0]) != v:t_dict
    \   || type(get(l:reports[0], 'structural_findings', v:null)) != v:t_list
        return [l:failure]
    endif

    let l:report = l:reports[0]
    if get(l:report, 'verdict', '') ==# 'ERROR'
        let l:failure.text = get(l:report, 'input_error', v:null)
        if type(l:failure.text) != v:t_string || empty(l:failure.text)
            let l:failure.text = 'LintLang could not inspect this buffer.'
        endif
        return [l:failure]
    endif

    let l:items = []
    for l:finding in l:report.structural_findings
        let l:line = get(l:finding, 'line', v:null)
        call add(l:items, {
        \   'lnum': type(l:line) == v:t_number && l:line > 0 ? l:line : 1,
        \   'type': index(['critical', 'high'], l:finding.severity) >= 0 ? 'E' : 'W',
        \   'code': l:finding.pattern_id,
        \   'text': l:finding.description,
        \   'detail': l:finding.suggestion,
        \})
    endfor

    return l:items
endfunction

call ale#linter#Define('markdown', {
\   'name': 'lintlang',
\   'executable': {buffer -> ale#Var(buffer, 'markdown_lintlang_executable')},
\   'command': function('s:GetCommand'),
\   'callback': function('s:Handle'),
\})
