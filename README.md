# hire66-resume-summary Skill

通用 Agent Skill：根据易招聘/Hire66 分享 URL 自动获取候选人列表、下载简历 PDF、提取文本/OCR、按规则评分，并生成 Excel 与 JSON 汇总。

## 兼容性

- Codex：复制到 `$CODEX_HOME/skills/hire66-resume-summary/`。
- OpenClaw：复制到 `<workspace>/skills/hire66-resume-summary/`、`~/.agents/skills/hire66-resume-summary/` 或 `~/.openclaw/skills/hire66-resume-summary/`。
- Claude Code / OpenCode / 其他 AgentSkills 风格工具：使用包含 `SKILL.md` 的目录安装。

## 安装

```bash
git clone <your-repo-url> hire66-resume-summary-skill
cd hire66-resume-summary-skill
python3 -m pip install -r requirements.txt
```

可选 OCR：

```bash
brew install tesseract tesseract-lang
```

如果运行在 Linux，请用系统包管理器安装 `tesseract-ocr` 和中文语言包。

## 使用

```bash
python3 scripts/hire66_resume_tool.py \
  --url "https://h.hire66.com/#/shareList?enterprise_id=...&operator_id=...&ding_share_id=...&mark=...&status=2" \
  --out ./hire66_output
```

输出：

- `hire66_candidates.xlsx`
- `hire66_candidates.json`
- `resumes/`
- `run_log.txt`

## 配置评分

复制并修改：

```bash
cp references/scoring_config.example.json scoring_config.json
```

运行时传入：

```bash
python3 scripts/hire66_resume_tool.py --url "<url>" --out ./hire66_output --config scoring_config.json
```

## 发布到 Git/Skill 平台前检查

```bash
python3 -m py_compile scripts/hire66_resume_tool.py
python3 scripts/hire66_resume_tool.py --help
```

不要提交真实候选人的输出目录、PDF、JSON 或 Excel。
