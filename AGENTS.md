# Agents & contributeurs

## Sonar local avant commit / deploy

Avant tout **commit**, `git push`, `deploy.ps1` / `deploy.bat`, ou tag de release :

1. **Lancer l’analyse SonarQube locale** (Docker) — **jamais** SonarCloud / token cloud.
2. **Corriger** les issues sur le *new code* (surtout `brain-overload`, bugs, vulnérabilités, smells High).
3. **Ne pas committer ni déployer** tant que le Quality Gate / issues bloquantes ne sont pas verts.

### Commande

```powershell
# Docker Desktop doit être démarré
.\scripts\sonar_local.ps1
```

UI locale : http://127.0.0.1:9000 (projet `SlotKeeper`).

Le script bootstrape le mot de passe admin local et un token dans `.sonar/local-token` (gitignored). Pas de SonarCloud.

Profil Python forcé : **Sonar way comprehensive** (pas le « core » trop léger). Quality gate locale : `new_violations = 0` + duplications (sans coverage, non branchée).

### Après correction

- Re-lancer `.\scripts\sonar_local.ps1 -SkipUp` (ou confirmer UI locale clean).
- Seulement ensuite : commit → push / deploy.

### Ne pas faire

- Analyser ou uploader vers **sonarcloud.io**.
- Commit / push / deploy en ignorant des alertes « on verra plus tard ».
- Committer `SONAR_LOCAL_TOKEN`, `SONAR_TOKEN`, `.scannerwork/`, volumes Docker.
