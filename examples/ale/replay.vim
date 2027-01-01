" Run with Vim or Neovim in an isolated session. See README.md.
set nomore
set noswapfile
set encoding=utf-8
let s:linter = 'ale_linters/markdown/lintlang.vim'
let &runtimepath = $LINTLANG_ALE_DIR . ',' . &runtimepath
let s:source = 'native'
if !filereadable($LINTLANG_ALE_DIR . '/' . s:linter)
    let s:source = 'fallback'
    let &runtimepath = expand('<sfile>:p:h') . ',' . &runtimepath
endif
call assert_equal(1, len(globpath(&runtimepath, s:linter, 0, 1)), 'one LintLang definition')
let g:ale_linters_explicit = 1
let g:ale_linters = {'markdown': ['lintlang']}
let g:ale_markdown_lintlang_executable = $LINTLANG_BIN
let g:ale_set_lists_synchronously = 1
let g:ale_lint_on_enter = 0
let g:ale_lint_on_filetype_changed = 0
let g:ale_lint_on_save = 0
let g:ale_lint_on_text_changed = 'never'
runtime plugin/ale.vim

function! s:LintCurrentBuffer() abort
    ALELint
    call ale#test#WaitForJobs(5000)
    return getloclist(0)
endfunction

let s:directory = tempname() . ' space'
call mkdir(s:directory, 'p')
try
    let s:clean = ['# Instructions', '', 'Reply only in JSON.']
    let s:file = s:directory . '/AGENTS.md'
    call writefile(s:clean, s:file)
    execute 'edit ' . fnameescape(s:file)
    setlocal filetype=markdown
    call append('$', 'Reply only in Markdown.')
    let s:diagnostics = s:LintCurrentBuffer()
    call assert_equal(1, len(s:diagnostics), 'unsaved conflict')
    if len(s:diagnostics) == 1
        call assert_match('multiple output formats', s:diagnostics[0].text)
        call assert_equal([1, 'W'], [s:diagnostics[0].lnum, s:diagnostics[0].type])
    endif
    call assert_equal(s:clean, readfile(s:file), 'linting preserves the file on disk')

    silent $delete _
    call assert_equal([], s:LintCurrentBuffer(), 'fixed buffer clears the warning')
    " An empty location list alone cannot distinguish a repeat from a skipped scan.
    let s:before = len(ale#history#Get(bufnr('')))
    call assert_equal([], s:LintCurrentBuffer(), 'repeat lint stays clear')
    let s:repeat = ale#history#Get(bufnr(''))[s:before :]
    call filter(s:repeat, 'v:val.status is# "finished"')
    call assert_equal([0], map(s:repeat, 'v:val.exit_code'), 'repeat scan ran and passed')

    silent %delete _
    let s:diagnostics = s:LintCurrentBuffer()
    call assert_equal(1, len(s:diagnostics), 'empty scan is an error')
    if len(s:diagnostics) == 1
        call assert_match('Nothing was inspected', s:diagnostics[0].text)
        call assert_equal('E', s:diagnostics[0].type)
    endif

    execute 'edit! ' . fnameescape(s:directory . '/notes.md')
    setlocal filetype=markdown
    call setline(1, s:clean + ['Reply only in Markdown.'])
    call assert_equal([], s:LintCurrentBuffer(), 'ordinary Markdown is outside scope')
finally
    call delete(s:directory, 'rf')
endtry

if !empty(v:errors)
    call writefile(v:errors, $LINTLANG_REPLAY_RESULT)
    cquit
endif
call writefile(['PASS: unsaved conflict, clear after fix and repeat, empty input, ordinary Markdown, disk preservation',
\   'ALE linter: ' . s:source],
\   $LINTLANG_REPLAY_RESULT)
qa!
