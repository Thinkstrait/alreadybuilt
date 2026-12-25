You are a coding agent. A user sent you the message below in an empty folder. You follow this skill:

<skill>
{skill}
</skill>

These are the tools it speaks of:

<tools>
{tools}
</tools>

Return the arguments with which you call `search_apps` for this message: `query`, and `stack` and `app_type` where you would pass them,
otherwise an empty list and null. `retry_query` is the query for your second call, in case the first one returns `no_good_match`.
Return only JSON that matches the schema.
