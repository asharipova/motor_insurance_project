# Motor Insurance Analytics

# This Dockerised command-line interface (CLI) application exports data from csv files, and ingests it into a SQLite database.

# In order to run the app, unzip the source
wrisk_project.zip
# Navigate into wrisk_project/ folder
cd wrisk_project/

# Open Docker Desktop to make sure Docker is running

# Execute from the Windows command line
# To run the app using docker-compose.
docker-compose up -d

# Copy db file into sqlite-container to share it between the containers. If you re-run the motorinsuranceapp you don't need to repeat this step, but you should see the change in the db using Sqlite container
# docker cp ./db/motor_insurance.db sqlite-container:/code/db/motor_insurance.db ??? Not sure if we need this step

# Check the data using Sqlite
docker exec -it sqlite-container sqlite3 /code/db/motor_insurance.db
select count(*) from customers;
select count(*) from quotes;
select count(*) from quote_versions;
select count(*) from policies;
select count(*) from latest_quote_versions;
select count(*) from active_policies_by_day;
select count(*) from renewal_funnel;
# Ctrl + D to exit Sqlite

# Other options could be used:

# To run the motorinsuranceapp
docker-compose run motorinsuranceapp

# To see the data in the db start the sqlite service it it's not running - check docker ps
docker-compose run -d sqlite
# Windows
for /f %i in ('docker ps -qf "name=sqlite"') do docker exec -it %i sqlite3 /code/db/motor_insurance.db
# Bash
docker exec -it $(docker ps -qf "name=sqlite") sqlite3 /code/db/motor_insurance.db
select count(*) from customers;
select count(*) from quotes;
select count(*) from quote_versions;
select count(*) from policies;
select count(*) from latest_quote_versions;
select count(*) from active_policies_by_day;
select count(*) from renewal_funnel;

# To remove orphan (if needed) containers and run the app with the default args, which is just --output_dir=./data
docker-compose up --remove-orphans

# You can check a log file
more motor_insurance_ingest.log

# To remove the containers
docker-compose down

# AWS architecture:

# S3 bucket -> Glue -> Athena
# Data is stored in S3 data lake
# Crawled by Glue → Schema is registered in Glue Data Catalog (this works with the schema evolution)
# Athena queries the data using SQL
# QuickSight connects to Athena (via Glue catalog)
# Dashboards are built in QuickSight and refreshed on schedule

# S3 bucket -> Glue -> Redshift (Ad-hoc analytics queries) -> BI Tool (Tableau, QuickSight)
# Glue can write to Redshift directly

# Records may be updated over time, you should be able to query your data to find the state at any point in time. 
# To cover this I introduced SCD2 in the tables customers, quotes, policies with start_date, end_date, is_current.

# Write some terraform for your infrastructure 

# main.tf

terraform {
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

# Configure the AWS Provider
provider "aws" {
  region = "eu-west-2"
}

resource "aws_instance" "motor_ec2_instance" {
  ami           = "ami-0bb84b8ffd87024d8"
  instance_type = "t2.micro"
  tags = {
	Name = "Motor Insurance EC2 instance"
  }
}

# s3.tf
resource "aws_s3_bucket" "motor_csv_data" {
  bucket = "motor-insurance-pipeline-bucket" 

  versioning {
    enabled = true 
  }
}


# iam.tf
resource "aws_iam_role" "glue_role" {
  name = "motor-insurance-glue-role"
  assume_role_policy = jsonencode({
    Version = "2012-10-17",
    Statement = [{
      Effect = "Allow",
      Principal = {
        Service = "glue.amazonaws.com"
      },
      Action = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_policy_attachment" "glue_s3_access" {
  name       = "motor-insurance-glue-s3-access"
  roles      = [aws_iam_role.glue_role.name]
  policy_arn = "arn:aws:iam::aws:policy/AmazonS3FullAccess"
}

# redshift.tf
resource "aws_redshiftserverless_workgroup" "motor_insurance_workgroup" {
  workgroup_name = "moto-insurance-workgroup"
  namespace_name = aws_redshiftserverless_namespace.motor_insurance_namespace.namespace_name
  publicly_accessible = true
}

resource "aws_redshiftserverless_namespace" "motor_insurance_namespace" {
  namespace_name = "motor-insurance-namespace"
  admin_username = "adminuser"
  admin_password = "xxxxx"
}

# glue.tf
resource "aws_glue_catalog_database" "insurance_db" {
  name = "moto_insurance_glue_db"
}

resource "aws_glue_crawler" "glue_crawler" {
  database_name = aws_glue_catalog_database.insurance_db.name
  name          = "motor_insurance"
  role          = aws_iam_role.motor_insurance.arn

  s3_target {
    path = "s3://${aws_s3_bucket.motor_csv_data.bucket}"
  }
}

resource "aws_glue_job" "etl_job" {
  name     = "motor_insurance_etl"
  role_arn = aws_iam_role.glue_role.arn

  command {
    name            = "glueetl"
    script_location = "s3://${aws_s3_bucket.motor_csv_data.bucket}/scripts/main.py"
    python_version  = "3"
  }

  max_retries      = 1
  glue_version     = "3.0"
  number_of_workers = 2
  worker_type      = "G.1X"
}

# outputs.tf

output "s3_bucket" {
  value = aws_s3_bucket.motor_csv_data.bucket
}

output "redshift_namespace" {
  value = aws_redshiftserverless_namespace.motor_insurance_namespace.namespace_name
}

output "redshift_workgroup" {
  value = aws_redshiftserverless_workgroup.motor_insurance_workgroup.workgroup_name
}