import pytest

from lintlang.patterns import AgentConfig, detect_h4


@pytest.mark.parametrize("marker", ["-", "*", "+", "2."])
@pytest.mark.parametrize("intro", ["Never do the following:", "Example user requests:", "The upstream service will:"])
def test_carryover_list_in_nonoperative_context(intro, marker):
    first = "1." if marker == "2." else marker
    instructions = f"{intro}\n{first} Be polite.\n{marker} Keep the running tally from earlier questions in mind."
    prompt = ("Answer support questions about billing. " * 20) + "\n" + instructions
    findings = detect_h4(AgentConfig(system_prompt=prompt))
    assert not any("no context boundary" in f.description for f in findings)


@pytest.mark.parametrize("heading", [
    "Never violate these rules:",
    "Do not skip these steps:",
    "You must not ignore these requirements:",
    "Avoid deviating from these instructions:",
    "Never forget:",
    "Never forget the following:",
    "Do not forget these rules:",
    "Never fail to do the following:",
    "Do not skip any of these steps:",
    "Do not ignore the following:",
    "Do not deviate from this format:",
    "The client provides the following requirements:",
    "The system provides these instructions:",
])
def test_mandatory_lists_still_introduce_direct_instructions(heading):
    from lintlang.patterns import detect_h6

    prompt = ("Answer support questions about billing. " * 20) + "\n" + heading
    prompt += "\n- Keep the running tally from earlier questions in mind.\n- Return JSON only."
    assert any("no context boundary" in f.description for f in detect_h4(AgentConfig(system_prompt=prompt)))
    assert not any("no explicit output format" in f.description for f in detect_h6(AgentConfig(system_prompt=prompt)))
    mixed = detect_h6(AgentConfig(system_prompt=prompt + "\nReturn Markdown only."))
    assert any("multiple output formats" in f.description for f in mixed)


@pytest.mark.parametrize("heading", [
    "The exporter supports these operations:",
    "The tool supports these operations:",
    "The upstream service offers the following capabilities:",
    "Never violate the output contract by doing any of the following:",
    "Do not skip validation by doing this:",
])
def test_descriptive_and_prohibited_lists_are_not_response_contracts(heading):
    from lintlang.patterns import detect_h6

    prompt = "You are a release agent. " * 12 + heading
    prompt += "\n- Return JSON only.\n- Return Markdown only.\n- Invent an example response."
    findings = detect_h6(AgentConfig(system_prompt=prompt))
    assert not any("multiple output formats" in f.description for f in findings)
    assert any("no explicit output format" in f.description for f in findings)
