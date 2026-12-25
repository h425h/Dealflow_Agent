# Hosting Tieout

The web app works on its own. The server is only needed for the parts that use a model.

## 1. The web app, on Vercel

1. In Vercel, import the GitHub repository.
2. Set **Root Directory** to `web`. Leave everything else as it is, because `web/vercel.json` has the settings.
3. Deploy. There are no environment variables to set.

Check it: open the site, choose **Check your own files**, add the four main CSV files from `demo/lintel`, and enter the figures from `demo/lintel/company.json`. The total should match the example.

## 2. A first model call, on your own computer

Use a normal AWS login. Don't put keys in the repository.

```
pip install -e ".[agent]"
export TIEOUT_PROVIDER=bedrock AWS_REGION=us-east-1
export TIEOUT_MODEL=global.anthropic.claude-sonnet-4-6    # an inference profile your account can use
python -m tieout ping-model
python -m tieout claims demo/lintel
python -m tieout memo demo/lintel --model
python -m tieout ask demo/lintel "Which customers would you call first?"
```

`aws bedrock list-inference-profiles` shows the model names your account can use. Each command prints the tokens it used. A single request stops after 12 model calls.

What to look for: `claims` should return the six figures in `demo/lintel/deck.txt` with nothing left out, and `memo` should end with "written by: model". If it says "template", the model kept typing figures and the plain memo was used.

## 3. The server, on AWS

`Dockerfile` builds one container that listens on port 8080.

| Setting | Meaning |
|---|---|
| `TIEOUT_PROVIDER=bedrock` | use the container's AWS role, with no keys |
| `AWS_REGION`, `TIEOUT_MODEL` | as above |
| `TIEOUT_TOKEN` | the access code people type to use model features. Without it they stay off |
| `TIEOUT_ORIGINS` | your Vercel address, so the browser may call the server |
| `TIEOUT_CALLS_PER_MINUTE` | default 12, for each running copy |

**On Bedrock AgentCore Runtime:** build for `linux/arm64`. It calls `/ping` and `/invocations`, which both exist. Set `TIEOUT_BEHIND_AGENTCORE=1` there and nowhere else, because it tells the container that AWS has already checked who is calling.

**On App Runner or ECS:** any architecture. Use `/ping` as the health check. The web app needs this option, because a browser can't sign AgentCore requests.

Give the role `bedrock:InvokeModel` and `bedrock:InvokeModelWithResponseStream` on the inference profile and its models, and nothing else. Set an AWS budget alert before sharing the address.

## 4. Join them up

1. In Vercel, set `VITE_API_URL` to the server's address.
2. In `web/vercel.json`, change `connect-src 'self'` to `connect-src 'self' https://your-server`. The browser blocks the call until you do.
3. Redeploy. An **Ask about these records** box appears, and says that using it sends the files to your server.
