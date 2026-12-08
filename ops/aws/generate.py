"""Generate deployment-specific AWS policies. Run locally outside Git or in CloudShell."""
import json, os, re, pathlib
get = os.environ.__getitem__
account,region,instance,subject=map(get,("ACCOUNT","REGION","INSTANCE","SUBJECT"))
assert re.fullmatch("[0-9]{12}",account) and re.fullmatch("[a-z]{2}-[a-z]+-[0-9]+",region)
assert re.fullmatch("i-[a-f0-9]{8,17}",instance)
assert re.fullmatch(r"repo:Jalilfasith(@[0-9]+)?/Weekbook(@[0-9]+)?:environment:production",subject)
dest=pathlib.Path.home()/"weekbook-policies"
dest.mkdir(exist_ok=True)
def write(name,data):
    (dest/(name+".json")).write_text(json.dumps(data,indent=2)+"\n")
def allow(actions,resource):
    return dict(Effect="Allow",Action=actions.split(),Resource=resource)
def policy(*rules):
    return dict(Version="2012-10-17",Statement=rules)
provider="token.actions.githubusercontent.com"
write("trust",policy(dict(Effect="Allow",Principal={"Federated":f"arn:aws:iam::{account}:oidc-provider/{provider}"},
    Action="sts:AssumeRoleWithWebIdentity",Condition={"StringEquals":{provider+":aud":"sts.amazonaws.com",provider+":sub":subject}})))
repos=[f"arn:aws:ecr:{region}:{account}:repository/weekbook/{name}" for name in ("api","web")]
login=allow("ecr:GetAuthorizationToken","*")
pull=allow("ecr:BatchGetImage ecr:GetDownloadUrlForLayer ecr:BatchCheckLayerAvailability",repos)
push=allow("ecr:InitiateLayerUpload ecr:UploadLayerPart ecr:CompleteLayerUpload ecr:PutImage ecr:DescribeImages",repos)
write("instance-pull",policy(login,pull))
write("github-ssh",policy(login,pull,push))
write("github-ssm",policy(login,pull,push,
    allow("ssm:SendCommand",[f"arn:aws:ssm:{region}:{account}:document/WeekbookRelease",f"arn:aws:ec2:{region}:{account}:instance/{instance}"]),
    allow("ssm:GetCommandInvocation","*")))
write("document",dict(schemaVersion="2.2",description="Run only the host-installed Weekbook release program",
 parameters={"Operation":{"type":"String","allowedValues":["deploy","rollback","rehearse"]},
 "Release":{"type":"String","allowedPattern":"^[0-9a-f]{40}$"}},
 mainSteps=[dict(action="aws:runShellScript",name="release",inputs=dict(timeoutSeconds="900",
 runCommand=["/usr/local/sbin/weekbook-release {{ Operation }} {{ Release }}"]))]))
print(dest)
