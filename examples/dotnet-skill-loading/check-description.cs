#:package Microsoft.Agents.AI@1.29.0

using System.Net;
using System.Text.RegularExpressions;
using Microsoft.Agents.AI;
using Microsoft.Extensions.AI;

if (args.Length != 2 || !File.Exists(Path.Combine(args[0], "SKILL.md")))
{
    Console.Error.WriteLine("Usage: check-description <directory containing SKILL.md> <expected description>");
    return 2;
}

using var client = new NoModelClient();
var agent = new ChatClientAgent(client);
using var provider = new AgentSkillsProvider(Path.GetFullPath(args[0]));
#pragma warning disable MAAI001 // Agent Framework 1.29 marks the invocation context experimental.
var invocation = new AIContextProvider.InvokingContext(agent, null, new AIContext());
var context = await provider.InvokingAsync(invocation);
#pragma warning restore MAAI001

var match = Regex.Match(context.Instructions ?? "", "<description>(.*?)</description>", RegexOptions.Singleline);
if (!match.Success)
{
    Console.Error.WriteLine("The provider did not advertise the skill description.");
    return 1;
}

string description = WebUtility.HtmlDecode(match.Groups[1].Value);
Console.WriteLine(description);
if (!string.Equals(description, args[1], StringComparison.Ordinal))
{
    Console.Error.WriteLine("The advertised description differs from the expected text.");
    return 1;
}

return 0;

sealed class NoModelClient : IChatClient
{
    public Task<ChatResponse> GetResponseAsync(IEnumerable<ChatMessage> messages, ChatOptions? options = null, CancellationToken cancellationToken = default)
        => throw new InvalidOperationException("This check does not call a model.");

    public IAsyncEnumerable<ChatResponseUpdate> GetStreamingResponseAsync(IEnumerable<ChatMessage> messages, ChatOptions? options = null, CancellationToken cancellationToken = default)
        => throw new InvalidOperationException("This check does not call a model.");

    public object? GetService(Type serviceType, object? serviceKey = null) => null;

    public void Dispose() { }
}
