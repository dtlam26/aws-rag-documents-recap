import json
import re
import boto3
import logging

logger = logging.getLogger()
logger.setLevel("DEBUG")

s3_client = boto3.client('s3')


def lambda_handler(event, context):
    """
    input format
    {
        "version": "1.0",
        "knowledgeBaseId": "",
        "bucketName": "",
        "dataSourceId": "",
        "ingestionJobId": "",
        "priorTask": "CHUNKING",
        "inputFiles": [
            {
                "contentBatches": [
                    {
                        "key": "aws-bedrock-knowledge_bases.JSON"
                    }
                ],
                "originalFileLocation": {
                    "type": "S3",
                    "s3_location": {
                        "uri": "s3://aws-s3-bucket/txt"
                    }
                }
            }
        ]
    }
    """

    """
    output format
    {
        "outputFiles": [{
            "originalFileLocation": {
                "type": "S3",
                "s3_location": {
                    "uri": "string"
                }
            },
            "fileMetadata": {
                "key1": "value1",
                "key2": "value2"
            },
            "contentBatches": [{
                "key": "string"
            }]
        }]
    }
    """
    logger.debug("Received event from Logger: \n" + json.dumps(event, indent=4))
    try:
        bucket_name = event.get('bucketName')
        input_files = event.get('inputFiles', [])
        output_files = []
        
        for input_file in input_files:
            content_batches = input_file.get('contentBatches', [])
            file_metadata = input_file.get('fileMetadata', {})
            original_file_location = input_file.get('originalFileLocation', {})
            output_content_batches = []
            
            for batch in content_batches:
                content_body = get_content_from_batch(batch, bucket_name)
                chunked_content = {"fileContents" : []}
                if content_body:
                    chunks = chunk_by_header_content_separation(content_body)
                    for chunk_data in chunks:
                        chunked_content["fileContents"].append(
                            {
                                "contentType": "text/plain",
                                "contentMetadata": {
                                    "heading": chunk_data["header"]
                                },
                                "contentBody": chunk_data["content"]
                            }
                        )

                output_key = get_output_key(batch)

                # Write processed content back to S3
                write_to_s3(bucket_name, output_key, chunked_content)
                
                # Add processed batch information
                output_content_batches.append({
                    'key': output_key
                })
            
            # Prepare output file information
            output_file = {
                'originalFileLocation': original_file_location,
                'fileMetadata': file_metadata,
                'contentBatches': output_content_batches
            }
            output_files.append(output_file)
        
        result = {'outputFiles': output_files}
        
        return result
    
    except Exception as e:
        logger.error(f"Error in lambda_handler: {str(e)}")
        raise

def get_output_key(batch):
    #avoid rewriting on the same data
    return f"Output/{batch['key']}" 

def chunk_by_header_content_separation(text: str) -> list[dict]:
    """
    classify header by ## or number
    Returns:
        List of dict keys: "heading", "content"
    """
    if not text or not text.strip():
        return []
    
    """
    {
        "fileContents": [
            {
                "contentBody": "",
                "contentMetadata": {},
                "contentType": "PLAIN_TEXT"
            },
            {
                "contentBody": "",
                "contentMetadata": {},
                "contentType": "PLAIN_TEXT"
            },
        ]
    }
    """

    concat_contents = "".join([content["contentBody"] for content in json.loads(text)["fileContents"]])    
    chunks = []
    lines = concat_contents.split('\r')
    
    current_header = ""
    current_content_lines = []
    
    header_pattern = re.compile(r'^(#+|\d+)(.+)$')
    logger.info(json.dumps(lines))
    for line in lines:
        if (line):
            line = line.strip()
            match = header_pattern.match(line)
            if match:
                add_header_content_to_chunk(current_header, current_content_lines, chunks)
                current_header = match.group(2).strip()
                current_content_lines = []
            else:
                current_content_lines.append(line)
    
    # last chunk
    add_header_content_to_chunk(current_header, current_content_lines, chunks)
    return chunks

def add_header_content_to_chunk(header, content_lines, chunk):
    content = '\n'.join(content_lines).strip()
    if content:
        chunk.append({
            "header": header,
            "content": content
        })

def get_content_from_batch(batch, bucket):
    source_key = batch['key']
    try:
        return read_s3_file(bucket, source_key)
    except Exception as e:
        logger.error(f"Error reading from S3: {str(e)}")
        return ""

def read_s3_file(bucket, key):
    response = s3_client.get_object(Bucket=bucket, Key=key)
    return json.loads(response['Body'].read().decode('utf-8'))

def write_to_s3(bucket, key, content):
    s3_client.put_object(Bucket=bucket, Key=key, Body=json.dumps(content))    
