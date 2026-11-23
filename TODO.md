# todos

- [x] fix the account page -> image preview
- [ ] fix form within app, by building the schemas, so that you can do sth like:

```python
form_data: UpdateUser

# based on a schema created like:
class UpdateUser(BaseModel):
    email: EmailStr
    username: str
    password: str
```

- [ ] in sidebar, add section for exporting reports topdf form!
  - plus info & conatct sections
- [ ] also add section for farrowing mother. keepinmg track of them and what not :) This might incorporate email reminders when due date is close... hence need for a task queue
- [x] the app is shared? When I have 10 diff users and each logs in they all see the same thing. make it personalised for each individual users dude!! This is called data isolation!?
- [ ] get the uptime monitor installed, simialr to github status! OSS: https://upptime.js.org/
- [ ] Master AWS and its configuration. This will involve learning Terraform for Infrastructure configuartion and Ansible to automate server configuration. Though not essential, they make future development and troubleshooting much simpler.
- [x] migrate from SQLite to ~MariaDB~Postgres
- [x] allow updating multiple images at the same time in Animal > Gallery
