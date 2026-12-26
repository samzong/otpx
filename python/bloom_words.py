from __future__ import annotations

PRIORITY_WORDS = [
    "openai", "macos", "github", "gitlab", "paypal", "tiktok", "wechat", "icloud",
    "iphone", "linkedin", "youtube", "chatgpt", "docusign", "onedrive", "whatsapp",
    "mailgun", "postmark", "resend", "brevo", "klaviyo", "mixpanel", "posthog",
    "segment", "algolia", "qdrant", "milvus", "chroma", "canva", "airtable",
    "clickup", "asana", "trello", "monday", "todoist", "obsidian", "logseq",
    "craft", "raycast", "alfred", "iterm", "neovim", "vscode", "pycharm",
    "goland", "webstorm", "rubymine", "phpstorm", "datagrip", "rider", "clion",
    "fleet", "sublime", "emacs", "airbnb", "shopify", "dropbox", "hubspot",
    "zendesk", "intercom", "datadog", "supabase", "netlify", "heroku", "twilio",
    "gmail", "outlook", "slack", "figma", "notion", "stripe", "vercel", "linear",
    "reddit", "discord", "twitter", "facebook", "snapchat", "telegram", "alipay",
    "taobao", "feishu", "dingtalk", "tencent", "huawei", "xiaomi", "lenovo",
    "samsung", "android", "windows", "ubuntu", "docker", "python", "golang",
    "react", "swift", "xcode", "homebrew", "webpack", "prisma", "drizzle",
    "redis", "kafka", "nginx", "caddy", "sentry", "grafana", "kibana", "elastic",
    "bigquery", "mistral", "gemini", "copilot", "cursor", "windsurf", "devin",
    "replit", "travis", "jenkins", "pulumi", "ansible", "vagrant", "postman",
    "insomnia", "swagger", "openapi", "protobuf", "sqlite", "mysql", "mariadb",
    "appwrite", "authjs", "clerk", "workos", "stytch", "descope", "keycloak",
    "oauth", "passkey", "graphql", "postgres", "mongodb", "fastapi", "nextjs",
    "nodejs", "deepseek", "fastmail", "bitwarden", "mailjet", "cognito", "authelia",
    "casdoor", "zscaler", "oktaauth", "pingid", "sendgrid", "sparkpost", "twilio",
    "onedrive", "paypal", "youtube", "icloud", "wechat", "tiktok", "gitlab",
]

BLOOM_BYTES = 512
BLOOM_K = 4


def fnv1a_64(data: bytes) -> int:
    h = 0xCBF29CE484222325
    for b in data:
        h = ((h ^ b) * 0x0100000001B3) & 0xFFFFFFFFFFFFFFFF
    return h


def build_bloom(words: list[str] | None = None, num_bytes: int = BLOOM_BYTES, k: int = BLOOM_K) -> bytes:
    words = PRIORITY_WORDS if words is None else words
    buf = bytearray(num_bytes)
    m = num_bytes * 8
    for w in words:
        lw = w.lower().encode("ascii")
        if not (5 <= len(lw) <= 8):
            continue
        h = fnv1a_64(lw)
        h1 = h & 0xFFFFFFFF
        h2 = ((h >> 32) | 1) & 0xFFFFFFFF
        for i in range(k):
            bit = (h1 + i * h2) % m
            buf[bit >> 3] |= 1 << (bit & 7)
    return bytes(buf)


def bloom_contains(bloom: bytes, word: str, k: int = BLOOM_K) -> bool:
    lw = word.lower().encode("ascii")
    m = len(bloom) * 8
    h = fnv1a_64(lw)
    h1 = h & 0xFFFFFFFF
    h2 = ((h >> 32) | 1) & 0xFFFFFFFF
    for i in range(k):
        bit = (h1 + i * h2) % m
        if (bloom[bit >> 3] & (1 << (bit & 7))) == 0:
            return False
    return True


if __name__ == "__main__":
    import random, string
    b = build_bloom()
    uniq = sorted({w.lower() for w in PRIORITY_WORDS if 5 <= len(w) <= 8})
    rng = random.Random(42)
    fps = 0
    trials = 20000
    for _ in range(trials):
        L = rng.randint(5, 8)
        s = "".join(rng.choice(string.ascii_lowercase) for _ in range(L))
        if s not in uniq and bloom_contains(b, s):
            fps += 1
    print(f"words={len(uniq)} bytes={len(b)} k={BLOOM_K} random_fp_rate={fps/trials:.5f}")
