local sarif_to_diagnostics = [[
  def inline: gsub("[\r\n]+"; " ");
  def severity: if . == "error" then "error" elif . == "warning" then "warning" else "info" end;
  try fromjson catch null |
  if (.runs | type) != "array" or (.runs | length) == 0 then
    "stdin:1:1: error: LintLang did not return a SARIF report"
  else
    .runs[] |
      (.results[]? |
        (.locations[0].physicalLocation.region // {}) as $region |
        "stdin:\($region.startLine // 1):\($region.startColumn // 1): " +
        "\(.level | severity): [\(.ruleId)] \(.message.text | inline)"),
      (.invocations[]? | select(.executionSuccessful == false) |
        if (.toolExecutionNotifications | length) == 0 then
          "stdin:1:1: error: LintLang could not inspect the skill"
        else
          .toolExecutionNotifications[] |
            "stdin:1:1: error: [\(.descriptor.id)] \(.message.text | inline)"
        end)
  end
]]

-- EFM starts in the skill directory. The command reads the buffer from stdin.
local lint_command = [[lintlang scan --format sarif --stdin-filename "$PWD/SKILL.md" - 2>/dev/null | jq -Rrs ']]
  .. sarif_to_diagnostics .. "'"

vim.lsp.config('lintlang_skill_efm', {
  cmd = { 'efm-langserver', '-c', vim.fn.stdpath('config') .. '/lintlang-efm.yaml' },
  filetypes = { 'markdown' },
  root_dir = function(bufnr, on_dir)
    local filename = vim.api.nvim_buf_get_name(bufnr)
    if vim.bo[bufnr].buftype == '' and vim.startswith(filename, '/') and vim.fs.basename(filename) == 'SKILL.md' then
      on_dir(vim.fs.dirname(filename))
    end
  end,
  settings = {
    languages = {
      markdown = {
        {
          lintCommand = lint_command,
          lintStdin = true,
          lintAfterOpen = true,
          lintIgnoreExitCode = true,
          lintSource = 'LintLang',
          lintFormats = { '%f:%l:%c: %trror: %m', '%f:%l:%c: %tarning: %m', '%f:%l:%c: %tnfo: %m' },
        },
      },
    },
  },
})

vim.lsp.enable('lintlang_skill_efm')
