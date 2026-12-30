---
iconize_icon: LiInbox
---
Requests lie here: what you want done in the project, in your own words.

# Summary
#protected/pilot/summary
<!-- spec:stats:start -->
<!-- spec:stats:end -->

# How to add a request

Create a new file in `pilot/requests/` and describe in it what should be done. Any file name will do. When there are pictures or other attachments, create a folder with a note of the same name inside it and put the attachments beside the note. Whether it is a feature, a bug or a change of something finished is worked out later.

Commit the new file: a request is picked up only after it is committed.

The `/lazy-pilot.create-request` command does the same and asks a few questions on the way.

# What happens next

1. The text is reviewed: questions for you appear right in the note, as lists with checkboxes.
2. When you approve the text, the `# Routing` section says what the request becomes in the specs. When there is a choice to make, tick one option.
3. The request is applied and moves to `pilot/requests/archive/`. A line above its title links everything it led to.
