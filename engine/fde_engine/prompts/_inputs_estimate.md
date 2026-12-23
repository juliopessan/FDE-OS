YOU GIVE THE INPUTS, THE ENGINE DOES THE ARITHMETIC. Do not calculate or write
any PERT value, total, buffer, week count or role total yourself, anywhere.
Where the estimate belongs in your artifact, write one block exactly like this;
the engine replaces it with the finished tables:

```json fde-estimate
{
  "phases": [
    {
      "name": "Assessment",
      "tasks": [
        {
          "task": "Review sample documents and data quality",
          "role": "data",
          "optimistic": 6,
          "mostLikely": 10,
          "pessimistic": 18,
          "basis": "Intake section 10: scan quality not assessed"
        }
      ]
    }
  ]
}
```

- Hours are plain numbers, with optimistic ≤ mostLikely ≤ pessimistic.
- `role` is one of: fde, integration, data, security. Give each task to the
  role that would really do it — these hours plan the team.
- No task above 16 most-likely hours. Break it down instead.
- `basis` names what in the intake the estimate rests on, in under 15 words.
- One block, valid JSON, no comments.

To cite a result in your prose, write its name in double braces and the engine
fills it in: {{estimate.headline}}, {{estimate.expected_hours}},
{{estimate.buffered_hours}}, {{estimate.solo_weeks}}, {{estimate.team_weeks}},
{{estimate.verdict}}. Your opening paragraph must use {{estimate.headline}}.
