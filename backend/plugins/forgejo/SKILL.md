# Forgejo

Forgejo keeps code repositories with their issues and pull requests, like GitHub.

You can only read. Creating, changing or deleting anything doesn't work yet. Say so instead of looking for a way around it.

## Rules
- A repository is always two arguments: `owner` and `repo`. For `apps/coffee-timer` they are `apps` and `coffee-timer`.
- If you don't know the owner or the exact name, run `repoSearch` first. Don't guess.
- Issues and pull requests share one numbering. Their number is the argument `index`.
- Lists are long. Always pass `limit`, 10 or less, and use `page` for more.
- You see what bean's account can see. Something "not found" may also be a repository bean wasn't added to.
- Name things as `owner/repo#12`. You don't get links, so never make one up.

## Actions for common jobs
Use these directly. Use find_actions for anything else, or to see every argument.

| Job | Action | Arguments |
| --- | --- | --- |
| Find a repository | `repoSearch` | `q`, `limit` |
| List the files | `GetTree` | `owner`, `repo`, `sha` (a branch name works), `recursive`: true, `per_page`: 100 |
| Read a file | `repoGetRawFile` | `owner`, `repo`, `filepath`, `ref` (a branch) |
| Recent commits | `repoGetAllCommits` | `owner`, `repo`, `sha` (a branch), `limit`, `stat`: false, `files`: false, `verification`: false |
| Issues in one repository | `issueListIssues` | `owner`, `repo`, `state`, `type`: issues, `limit` |
| Issues everywhere | `issueSearchIssues` | `q`, `state`, `type`, `limit` |
| One issue and its comments | `issueGetIssue`, then `issueGetComments` | `owner`, `repo`, `index` |
| Pull requests | `repoListPullRequests` | `owner`, `repo`, `state`, `limit` |
| What a pull request changes | `repoGetPullRequestFiles`, then `repoDownloadPullDiffOrPatch` | `owner`, `repo`, `index`, and `diffType`: diff for the second |
| Did the checks pass | `repoGetCombinedStatusByRef` | `owner`, `repo`, `ref` |

Before you read a big diff, look at the list of changed files, and read only the files that matter.
