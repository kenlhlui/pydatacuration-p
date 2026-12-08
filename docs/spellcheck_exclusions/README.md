# Spelling Exclusions

The spelling check (`potential_typos`) flags words in a dataset's title, subtitle, alternative title, description and notes that aren't in its English dictionary. To stop it flagging words that are correct, such as project names, instruments or field-specific terms, list them in an exclusions file.

---

## Adding Words

Add the words to `spellcheck_exclusions.txt` in the resources directory (`RES_DIR`), one per line:

```text
dataset
dataverse
lidar
photogrammetry
```

- **Case doesn't matter:** `Borealis` also excludes `borealis`.
- **Every word in the file is excluded:** there are no comments, so text after a `#` is excluded too.
- **Changes apply from the next curation.** There's no need to restart the app.

With Docker, edit `res/spellcheck_exclusions.txt` on the host. `docker-compose.yml` mounts that folder as the resources directory.

---

## Words You Don't Need to Add

The check already skips:

- **Capitalized words,** except the first word of a sentence. Most names and acronyms are skipped this way.
- **Words with anything other than letters,** such as `CO2` or `co-author`.

---

## Notes

- The check runs only when the checklist selects it: an item must list `potential_typos` in its `automated_check_ids`. See [Checklist](../checklist/README.md).
- If the file is missing, the check still runs, without exclusions, so it flags more words. The log shows a warning with the path it looked for.
