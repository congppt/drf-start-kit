
# # Check if there are any uncommitted changes
# if [[ -n $(git status --porcelain) ]]; then
#   echo "Error: There are uncommitted changes. Please commit your changes before running this script."
#   exit 1
# fi

# TAG=$(git rev-parse --short HEAD)
# Information about Docker registry and image
REGISTRY_URL=""
IMAGE_NAME=""

if [[ -z "$REGISTRY_URL" || -z "$IMAGE_NAME" ]]; then
  echo "Error: REGISTRY_URL and IMAGE_NAME must be set before building." >&2
  exit 1
fi

# Check if --prod flag is passed
if [[ "$1" == "--prod" ]]; then
  echo "Building production image..."
else
  echo "Building test image..."
  IMAGE_NAME="${IMAGE_NAME}_beta"
fi

# Build image Docker
docker build -t $IMAGE_NAME --platform linux/amd64 .

# # Attach image with tag (full tag)
# docker tag $IMAGE_NAME $REGISTRY_URL/$IMAGE_NAME:$TAG

# # Push image to registry with tag
# docker push $REGISTRY_URL/$IMAGE_NAME:$TAG

# Attach image with tag -latest
docker tag $IMAGE_NAME $REGISTRY_URL/$IMAGE_NAME:latest

# Push image to registry with tag 'latest'
docker push $REGISTRY_URL/$IMAGE_NAME:latest

# Remove image local (Keep for cached layers)
# docker rmi $IMAGE_NAME
# docker rmi $REGISTRY_URL/$IMAGE_NAME:$TAG
docker rmi $REGISTRY_URL/$IMAGE_NAME:latest
