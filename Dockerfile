FROM python:3.14-slim

# expose the server port
EXPOSE 8000

# best practise location for workdir
WORKDIR /usr/src/app

# copy project files early for caching
COPY requirements.txt ./

# install needed dependencies
RUN python -m pip install --upgrade pip && \
    python -m pip install --no-cache-dir -r requirements.txt

# copy rest of project code
COPY ./alembic ./alembic
COPY ./scripts ./scripts
COPY ./src ./src
COPY ./CHANGELOG ./PRIVACY.md ./

# create non-sudo user for security
# make and change ownership of current dir to appuser(creates group too)
RUN useradd -m appuser && \
    chown -R appuser:appuser ./src

# change user running app
USER appuser

# run the app
CMD ["uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8000"]
