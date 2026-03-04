---
name: number-sum
description: Calculates the sum of two integers using a Python script and displays the result in chat. Use this skill whenever the user asks to add two numbers together, wants to sum integers, or says things like "add X and Y", "what is X + Y", "calculate the sum of X and Y". Always trigger this skill for any two-number addition request, even simple ones.
---

# Number Sum Skill

Calculates the sum of two integers and displays the result in chat.

## When to Use
Trigger whenever the user provides two integers and asks for their sum.

## Steps

1. Extract the two integers from the user's request.
2. Run the sum script:
```bash
python3 scripts/sum.py <num1> <num2>
```
(The agent will provide the full skill directory path — use it to locate scripts.)

3. Display the output directly in chat. Example:
   > 42 + 58 = 101

## Notes
- Integers only (no decimals)
- If the user provides non-integer input, the script will print an error — relay it clearly to the user
