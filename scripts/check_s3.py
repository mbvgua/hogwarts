"""
Quick script to verify AWS S3 credentials and permissions. It checks that your
.env credentials can upload to and delete from your S3 bucket without needing
to go through the full application flow.

Run with:
    $ python -m scripts.check_s3

"""

from io import BytesIO

from botocore.exceptions import BotoCoreError, ClientError

from src.config import get_settings
from src.utils.images import _get_s3_client

settings = get_settings()


def check_s3_connection():
    s3 = _get_s3_client()

    print(f"Bucket: {settings.aws_bucket_name}")
    print(f"Region: {settings.aws_region}")
    print()

    test_key = "profiles/test.txt"

    try:
        s3.upload_fileobj(
            BytesIO(b"test"),
            settings.aws_bucket_name,
            test_key,
            ExtraArgs={"ContentType": "text/plain"},
        )
        print("Upload: SUCCESS")
    except (BotoCoreError, ClientError) as exc:
        print(f"Upload: FAILED - {exc}")
        return

    try:
        s3.delete_object(Bucket=settings.aws_bucket_name, Key=test_key)
        print("Delete: SUCCESS")
    except (BotoCoreError, ClientError) as exc:
        print(f"Delete: FAILED - {exc}")
        return

    print()
    print("All tests passed! Your S3 configuration is working.")


if __name__ == "__main__":
    check_s3_connection()
