#!/usr/bin/env python3
"""Upload images to S3 / Cloudflare R2 and return a stable public URL.

Never hand Meta a presigned, expiring URL: Meta may fetch the image later and
may retry, and an expired link fails the publish.
"""
import boto3
from botocore.config import Config

from ig_common import env


def _client(endpoint=None):
    endpoint = endpoint or env("S3_ENDPOINT_URL", required=False)
    # Path-style for custom endpoints such as Cloudflare R2; virtual-hosted for AWS S3
    # (AWS is deprecating path-style for new buckets).
    kwargs = {
        "aws_access_key_id": env("S3_ACCESS_KEY_ID"),
        "aws_secret_access_key": env("S3_SECRET_ACCESS_KEY"),
        "region_name": env("S3_REGION", required=False, default="auto"),
        "config": Config(s3={"addressing_style": "path" if endpoint else "virtual"}),
    }
    if endpoint:
        kwargs["endpoint_url"] = endpoint
    return boto3.client("s3", **kwargs)


def upload_image(path, key):
    bucket = env("S3_BUCKET")
    _client().upload_file(str(path), bucket, key,
                          ExtraArgs={"ContentType": "image/jpeg"})
    base = env("PUBLIC_MEDIA_BASE_URL").rstrip("/")
    return f"{base}/{key.lstrip('/')}"


def delete_key(key):
    _client().delete_object(Bucket=env("S3_BUCKET"), Key=key)
