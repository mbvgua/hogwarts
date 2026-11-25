# TODO

- [x] migrate from SQLite to ~MariaDB~Postgres
- [x] allow updating multiple images at the same time in Animal > Gallery
- [x] perform data isolation: as is the app is shared. When I have 10 diff users and each logs in they all see the same thing. make it personalised for each individual users
- [ ] make the contact form work. I should be able to receive emails sent from the website, and see whom they came from
- [ ] utilise a task Queue(maybe Celery), which ensures unsent emails dont get lost in the nether
- [ ] use schemas within the app to get various user data from the forms in the templates like so:

```python
# creating a schema like this in schemas/users.py:
class UpdateUser(BaseModel):
    email: EmailStr
    username: str
    password: str

# allows me to simply do this in an endpoint that consumes data from a form with similar inputs
form_data: UpdateUser
```

- [ ] implement additional functions in the sidebar, includingbut not limited to:
  - tracking farrowing & weaning periods. This might incorporate email reminders when due date is close... hence need for a task queue to be already implemented
  - reports section for exporting reports to pdf/csv/excel format
- [ ] install and configure an uptime monitor(like uptimeKuma) which is similar to github status but open source
- [ ] Master AWS and its configuration. This will involve learning Terraform for Infrastructure configuartion and Ansible to automate server configuration. Though not essential, they make future development and troubleshooting much simpler. Also as Im using NeonDB, this is not very urgent.
- [ ] testing! testing! testing!
